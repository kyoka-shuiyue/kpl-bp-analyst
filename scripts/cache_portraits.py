#!/usr/bin/env python3
"""按清单缓存缺少的英雄头像和赛事标志。只读取固定的公开图源，不覆盖已有文件。"""
import argparse
import hashlib
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
from queue import Empty, Queue
import struct
from tempfile import NamedTemporaryFile
from threading import Thread
from time import monotonic
from urllib.parse import urlsplit

from public_assets import asset_path, portrait_source


MAX_BYTES = 1024 * 1024
WORKERS = 6


def image_size(raw):
    """官方源的 .jpg 路径也会返回 PNG，按实际字节检查格式、尺寸和结束标记。"""
    if (raw.startswith(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR') and len(raw) >= 57
            and b'IDAT' in raw and raw.endswith(b'\x00\x00\x00\x00IEND\xaeB`\x82')):
        return 'image/png', *struct.unpack_from('>II', raw, 16)
    if raw.startswith(b'\xff\xd8\xff') and raw.endswith(b'\xff\xd9'):
        i = 2
        while i + 9 < len(raw) and raw[i] == 255:
            marker = raw[i + 1]
            size = int.from_bytes(raw[i + 2:i + 4], 'big')
            if size < 2 or i + 2 + size > len(raw) or marker == 0xda:
                break
            if marker in (0xc0, 0xc1, 0xc2) and size >= 8 and b'\xff\xda' in raw[i + 2 + size:]:
                height, width = struct.unpack_from('>HH', raw, i + 5)
                return 'image/jpeg', width, height
            i += 2 + size
    raise ValueError('图像格式或结构无效')


def verify(raw, entry):
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError('图片大小超出限制')
    if hashlib.sha256(raw).hexdigest() != entry['sha256']:
        raise ValueError('图片摘要与清单不符')
    mime, width, height = image_size(raw)
    if (not 1 <= width == height <= 1024 or entry.get('width', width) != width
            or entry.get('height', height) != height or entry.get('mime', mime) != mime):
        raise ValueError('图片格式或尺寸与清单不符')


def download(url, timeout):
    # 直接连接固定 HTTPS 主机，不跟随重定向，不附带凭据、来源页或阵容数据。
    source = urlsplit(url)
    conn = HTTPSConnection(source.hostname, timeout=timeout)
    try:
        conn.request('GET', source.path)
        response = conn.getresponse()
        if response.status != 200:
            raise OSError('图源不可用')
        if response.length is not None and response.length > MAX_BYTES:
            raise ValueError('图片大小超出限制')
        return response.read(MAX_BYTES + 1)
    finally:
        conn.close()


def save_new(path, raw):
    """先写临时文件，再原子创建新链接。并发写入者已有的目标不会被覆盖。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        staged = Path(tmp.name)
        try:
            tmp.write(raw)
            tmp.close()
            os.link(staged, path)
        finally:
            tmp.close()
            staged.unlink(missing_ok=True)


def cache_portraits(root, manifest, names, *, include_logo=False, offline=False, budget=12):
    root = Path(root).resolve()
    entries = [(name, manifest.get('heroes', {}).get(name)) for name in sorted(set(names))]
    if include_logo:
        entries.insert(0, ('logo', manifest.get('logo')))
    result = {'cached': [], 'downloaded': [], 'unavailable': {}}
    pending = []
    for name, entry in entries:
        try:
            url = portrait_source(entry, logo=name == 'logo')
            path = asset_path(root, entry['file'])
            if path != root / entry['file']:
                raise ValueError('缓存路径不可经过链接')
            if path.exists():
                with path.open('rb') as existing:
                    verify(existing.read(MAX_BYTES + 1), entry)
                result['cached'].append(name)
            elif offline:
                result['unavailable'][name] = '未缓存'
            else:
                pending.append((name, entry, path, url))
        except ValueError as error:
            result['unavailable'][name] = str(error)
        except OSError:
            result['unavailable'][name] = '缓存不可读'

    # 每张图只请求一次。工作线程仅读取公开字节，超时退出后不再写入缓存。
    deadline = monotonic() + budget
    completed = Queue()
    failures = 0

    def request(name, url):
        try:
            raw = download(url, min(3, max(.1, deadline - monotonic())))
            completed.put((name, raw, None))
        except (OSError, HTTPException, ValueError):
            completed.put((name, None, '图源不可用'))

    for start in range(0, len(pending), WORKERS):
        if failures >= 3 or monotonic() >= deadline:
            break
        batch = pending[start:start + WORKERS]
        lookup = {name: (entry, path) for name, entry, path, _ in batch}
        for name, _, _, url in batch:
            Thread(target=request, args=(name, url), daemon=True).start()
        for _ in batch:
            try:
                name, raw, error = completed.get(timeout=max(0, deadline - monotonic()))
            except Empty:
                break
            entry, path = lookup[name]
            if error:
                result['unavailable'][name] = error
                if name != 'logo':
                    failures += 1
                continue
            try:
                verify(raw, entry)
                save_new(path, raw)
                result['downloaded'].append(name)
            except ValueError as error:
                result['unavailable'][name] = str(error)
            except OSError:
                result['unavailable'][name] = '缓存不可写或已有文件'
    result['downloaded'].sort()
    for name, *_ in pending:
        if name not in result['downloaded']:
            result['unavailable'].setdefault(name, '下载超时或图源连续失败')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--names', nargs='+', help='按英雄完整名称选择')
    selection.add_argument('--all', action='store_true', help='缓存清单内所有头像和赛事标志')
    parser.add_argument('--logo', action='store_true', help='包含赛事标志')
    parser.add_argument('--offline', action='store_true', help='仅检查本地图片，不发出请求')
    args = parser.parse_args()
    if not (args.all or args.names or args.logo):
        parser.error('请指定 --names、--logo 或 --all')
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / 'assets/visual-assets.json').read_text(encoding='utf8'))
    names = manifest['heroes'] if args.all else args.names or []
    result = cache_portraits(root, manifest, names, include_logo=args.all or args.logo,
                             offline=args.offline, budget=45)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result['unavailable']))


if __name__ == '__main__':
    raise SystemExit(main())
