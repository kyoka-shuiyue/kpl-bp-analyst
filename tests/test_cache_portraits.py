"""不访问网络，覆盖图片缓存和预制页面的边界。"""
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from cache_portraits import MAX_BYTES, WORKERS, cache_portraits, download, verify
from public_assets import portrait_source
from role_rankings import render_rankings


def png():
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    header = struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) +
            chunk(b'IDAT', zlib.compress(b'\x00\xff\xff\xff')) + chunk(b'IEND', b''))


def entry(i):
    return dict(hero_id=i, file=f'assets/heroes/{i}.jpg', sha256=hashlib.sha256(png()).hexdigest(),
                source_url=f'https://game.gtimg.cn/images/yxzj/img201606/heroimg/{i}/{i}.jpg')


class CachePortraitTests(unittest.TestCase):
    def test_download_once_and_never_overwrite_or_repair_existing_file(self):
        manifest = {'heroes': {'甲': entry(1), '乙': entry(2)}}
        with tempfile.TemporaryDirectory() as root, patch('cache_portraits.download', return_value=png()) as get:
            path = Path(root) / entry(1)['file']
            first = cache_portraits(root, manifest, ['甲', '甲'])
            self.assertEqual(first['downloaded'], ['甲'])
            self.assertEqual(path.read_bytes(), png())
            self.assertFalse((Path(root) / entry(2)['file']).exists())
            self.assertEqual(cache_portraits(root, manifest, ['甲'])['cached'], ['甲'])
            path.write_bytes(b'preserve')
            self.assertIn('甲', cache_portraits(root, manifest, ['甲'])['unavailable'])
            self.assertEqual(path.read_bytes(), b'preserve')
            get.assert_called_once()

    def test_invalid_sources_and_paths_are_never_requested(self):
        for fields in ({'source_url': 'https://game.gtimg.cn.example.org/1.jpg'},
                       {'source_url': entry(1)['source_url'] + '?query=1'},
                       {'hero_id': 2}, {'hero_id': True}, {'sha256': ''},
                       {'file': '../other.png'}, {'file': 'assets/heroes/2.jpg'}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                portrait_source(dict(entry(1), **fields))
        with patch('cache_portraits.HTTPSConnection') as client:
            client.return_value.getresponse.return_value.status = 302
            with self.assertRaises(OSError):
                download(portrait_source(entry(1)), 1)
            client.return_value.request.assert_called_once_with('GET', '/images/yxzj/img201606/heroimg/1/1.jpg')
            client.return_value.getresponse.return_value.read.assert_not_called()

    def test_corrupt_oversized_or_mismatched_response_is_rejected(self):
        for raw in (b'<html>', png()[:-8], b'a' * (MAX_BYTES + 1)):
            with self.assertRaises(ValueError):
                verify(raw, dict(entry(1), sha256=hashlib.sha256(raw).hexdigest()))
        with self.assertRaises(ValueError):
            verify(png(), dict(entry(1), width=100))
        with tempfile.TemporaryDirectory() as root, patch('cache_portraits.download', return_value=png()):
            manifest = {'heroes': {'甲': dict(entry(1), sha256='0' * 64)}}
            self.assertIn('甲', cache_portraits(root, manifest, ['甲'])['unavailable'])
            self.assertFalse((Path(root) / entry(1)['file']).exists())

    def test_offline_prohibits_requests_and_failed_batch_stops_early(self):
        heroes = {str(i): entry(i) for i in range(1, 30)}
        with tempfile.TemporaryDirectory() as root, patch('cache_portraits.download', side_effect=OSError) as get:
            cache_portraits(root, {'heroes': heroes}, heroes, offline=True)
            get.assert_not_called()
            info = cache_portraits(root, {'heroes': heroes}, heroes)
            self.assertEqual(len(info['unavailable']), len(heroes))
            self.assertEqual(get.call_count, WORKERS)

    def test_linked_ranking_uses_relative_then_allowed_remote_urls_and_no_binary_portraits(self):
        with tempfile.TemporaryDirectory() as tmp, patch('cache_portraits.download') as get:
            page = Path(tmp) / 'linked.html'
            render_rankings(page, linked_portraits=True)
            html = page.read_text(encoding='utf8')
            assets = json.loads(html.split('<script id="ranking-data" type="application/json">')[1]
                                .split('</script>')[0])['assets']
            manifest = json.loads((ROOT / 'assets/visual-assets.json').read_text(encoding='utf8'))
            self.assertEqual(set(assets['links']), set(assets['heroes']) | {'logo'})
            for name, links in assets['links'].items():
                item = manifest['logo'] if name == 'logo' else manifest['heroes'][name]
                self.assertEqual(links, ['../'+item['file'], portrait_source(item, logo=name == 'logo')])
                uri = assets['logo'] if name == 'logo' else assets['heroes'][name]
                self.assertTrue(uri.startswith('data:image/svg+xml;base64,'))
            self.assertIn('referrerpolicy="no-referrer"', html)
            self.assertIn("brand.referrerPolicy='no-referrer'", html)
            render_rankings(page)
            self.assertNotIn('https://game.gtimg.cn/', page.read_text(encoding='utf8'))
            get.assert_not_called()


if __name__ == '__main__':
    unittest.main()
