"""离线报告共用的缓存校验和原创字徽。字徽只用于展示，不写入头像缓存。"""
import base64
import hashlib
import re
from html import escape
from pathlib import Path


def portrait_source(entry, *, logo=False):
    """只认清单内固定的官方公开地址、明确的图片路径和完整摘要。"""
    if not isinstance(entry, dict) or not re.fullmatch(r'[a-f0-9]{64}', str(entry.get('sha256', ''))):
        raise ValueError('缺少有效的图片摘要')
    if logo:
        url = 'https://kpl.qq.com/images/main-logo.png'
        paths = ('assets/kpl-2026/kpl-emblem.png',)
    else:
        hero_id = entry.get('hero_id')
        if type(hero_id) is not int or not 0 < hero_id < 10**8:
            raise ValueError('英雄编号无效')
        url = f'https://game.gtimg.cn/images/yxzj/img201606/heroimg/{hero_id}/{hero_id}.jpg'
        paths = (f'assets/heroes/{hero_id}.png', f'assets/heroes/{hero_id}.jpg')
    if entry.get('source_url') != url or entry.get('file') not in paths:
        raise ValueError('图片来源或缓存路径不在允许范围')
    return url


def asset_path(root, relative):
    if not isinstance(relative, str) or not relative.strip():
        raise ValueError('素材文件路径缺失')
    root = Path(root).resolve()
    target = (root / relative).resolve()
    if not target.is_relative_to(root):
        raise ValueError('素材路径越过Skill目录')
    return target


def cached_image(root, entry):
    """只有文件或条目缺失才允许回退。已有缓存校验失败时终止。"""
    if entry is None:
        return None
    path = asset_path(root, entry['file'])
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None
    if entry.get('sha256') and hashlib.sha256(raw).hexdigest() != entry['sha256']:
        raise ValueError(f'素材缓存与核验清单不一致：{path.name}')
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):
        mime = 'image/png'
    elif raw.startswith(b'\xff\xd8\xff'):
        mime = 'image/jpeg'
    elif raw.startswith(b'RIFF') and raw[8:12] == b'WEBP':
        mime = 'image/webp'
    else:
        raise ValueError(f'素材不是支持的PNG/JPEG/WebP图片：{path.name}')
    return _data_uri(mime, raw)


def _data_uri(mime, raw):
    return f'data:{mime};base64,' + base64.b64encode(raw).decode('ascii')


# 取约定俗成的简称，区分同姓、同系列英雄和元流之子的不同形态。
_SHORT = {
    '宫本武藏': '宫本', '鲁班七号': '七号', '鲁班大师': '大师', '心魔六耳': '六耳',
    '马可波罗': '马可', '兰陵王': '兰陵', '不知火舞': '火舞', '娜可露露': '露露',
    '太乙真人': '太乙', '东皇太一': '东皇', '干将莫邪': '干将', '诸葛亮': '诸葛',
    '百里守约': '守约', '百里玄策': '玄策', '上官婉儿': '婉儿', '公孙离': '阿离',
    '司马懿': '司马', '夏侯惇': '夏侯', '司空震': '司空', '阿古朵': '阿古',
    '少司缘': '少司', '大司命': '大司', '老夫子': '夫子', '鬼谷子': '鬼谷',
    '安琪拉': '安琪', '雅典娜': '雅典', '米莱狄': '米莱', '夏洛特': '夏洛',
    '莱西奥': '莱西', '朵莉亚': '朵莉', '卢雅那': '雅那',
}

_TONES = (
    ('#46718b', '#152f49'), ('#56796b', '#183d39'), ('#83606e', '#44263e'),
    ('#71698f', '#302e56'), ('#916953', '#4b2d2a'), ('#347b83', '#123b4b'),
)


def hero_badge(name):
    label = _SHORT.get(name, name[-2:])
    light, deep = _TONES[hashlib.sha256(name.encode('utf8')).digest()[0] % len(_TONES)]
    size = 53 if len(label) == 1 else 38
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="120" height="120" viewBox="0 0 120 120">
<title>{escape(name)} · 字徽</title>
<defs><linearGradient id="g" x2=".65" y2="1">
<stop stop-color="{light}"/><stop offset="1" stop-color="{deep}"/></linearGradient></defs>
<rect width="120" height="120" fill="url(#g)"/>
<path d="M0 0H120V20Q39 15 0 84Z" fill="#fff" opacity=".07"/>
<g fill="none" stroke="#f1dbac" stroke-width="1.5">
<path d="M0 53Q15 18 50 16M70 16Q105 18 120 53M0 67Q15 102 50 104M70 104Q105 102 120 67" opacity=".73"/>
<path d="M0 9Q60 55 120 9M0 111Q60 65 120 111" opacity=".22"/></g>
<path fill="#ffe4ad" d="M60 9l6 7-6 7-6-7zM60 100l4 4-4 4-4-4z"/>
<text x="60" y="{60 + round(size * .35)}" text-anchor="middle" font-family="Microsoft YaHei,PingFang SC,Noto Sans CJK SC,sans-serif" font-weight="700" font-size="{size}" fill="#fffaf0">{escape(label)}</text>
</svg>'''
    return _data_uri('image/svg+xml', svg.encode('utf8'))


def bp_mark():
    svg = '''<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100">
<title>BP</title>
<rect x="3" y="3" width="94" height="94" rx="31" fill="#273d47" stroke="#b19051" stroke-width="5"/>
<path d="M16 24Q50 6 84 24M16 76Q50 94 84 76" fill="none" stroke="#f0d59c" stroke-width="3"/>
<text x="50" y="68" fill="#ffefcb" font-family="Arial,sans-serif" font-size="51" font-weight="700" text-anchor="middle">BP</text>
</svg>'''
    return _data_uri('image/svg+xml', svg.encode('utf8'))


def report_assets(root, manifest, hero_names):
    background = cached_image(root, manifest.get('background') or manifest.get('kv'))
    if not background:
        raise ValueError('素材清单或本地缓存缺少背景')
    logo = manifest.get('logo')
    logo_uri = cached_image(root, logo)
    emblem = (dict(uri=logo_uri, kind='cache', source_url=logo.get('source_url')) if logo_uri
              else dict(uri=bp_mark(), kind='bp_mark', source_url=None))
    heroes = {}
    for name in sorted(set(hero_names)):
        entry = manifest.get('heroes', {}).get(name)
        uri = cached_image(root, entry)
        heroes[name] = dict(uri=uri or hero_badge(name), kind='cache' if uri else 'monogram',
                            source_url=entry.get('source_url') if uri else None,
                            hero_id=(entry or {}).get('hero_id'))
    # 原图未使用时，不把字徽标成来自官方图源。
    sources = []
    if logo_uri or any(image['kind'] == 'cache' for image in heroes.values()):
        sources = [s for s in manifest.get('sources', [])
                   if logo_uri or s.get('url') != (logo or {}).get('source_url')]
    return background, dict(logo=emblem, heroes=heroes, sources=sources)
