"""完整白金预览和传入的真实阵容必须各用自己的数据。"""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from annual_coach_strength import load_ratings
from public_assets import hero_badge, report_assets


def render_cli(folder, *input_args):
    return subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(ROOT / "scripts/render_report.py"),
         *input_args, "--offline", "--output", "index.html"],
        cwd=folder, capture_output=True, encoding="utf-8",
    )


def read_report(folder):
    html = (Path(folder) / "index.html").read_text(encoding="utf-8")
    payload = html.split('<script id="report-data" type="application/json">', 1)[1]
    return json.loads(payload.split("</script>", 1)[0])


class PlatinumPreviewTests(unittest.TestCase):
    def test_missing_cache_uses_local_monograms_and_neutral_bp_mark(self):
        with tempfile.TemporaryDirectory() as folder:
            manifest = json.loads((ROOT / 'assets/visual-assets.json').read_text(encoding='utf8'))
            for entry in [manifest['logo'], *manifest['heroes'].values()]:
                entry['file'] = 'assets/absent/' + Path(entry['file']).name
            custom = Path(folder) / 'manifest.json'
            custom.write_text(json.dumps(manifest), encoding='utf8')
            result = render_cli(folder, '--preview', '--assets', str(custom))
            self.assertEqual(result.returncode, 0, result.stderr)
            assets = read_report(folder)['assets']
            self.assertEqual(assets['sources'], [])
            self.assertEqual(assets['logo']['kind'], 'bp_mark')
            self.assertIn(b'>BP</text>', base64.b64decode(assets['logo']['uri'].split(',')[1]))
            self.assertEqual(len(assets['heroes']), 10)
            for name, item in assets['heroes'].items():
                self.assertEqual(item['uri'], hero_badge(name))
                self.assertEqual(item['kind'], 'monogram')
                self.assertIsNone(item['source_url'])

    def test_all_indexed_monograms_are_distinct_and_valid_svg(self):
        manifest = json.loads((ROOT / 'assets/visual-assets.json').read_text(encoding='utf8'))
        labels = set()
        for name in manifest['heroes']:
            uri = hero_badge(name)
            self.assertTrue(uri.startswith('data:image/svg+xml;base64,'))
            svg = ET.fromstring(base64.b64decode(uri.split(',')[1]))
            label = svg.find('{http://www.w3.org/2000/svg}text').text
            self.assertIn(len(label), (1, 2))
            self.assertNotIn(label, labels)
            labels.add(label)
        ET.fromstring(base64.b64decode(hero_badge('<&').split(',')[1]))

    def test_authorized_cache_fallback_and_path_and_digest_checks(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            raw = b'\x89PNG\r\n\x1a\n'
            (root / 'local.png').write_bytes(raw)
            entry = dict(file='local.png', sha256=hashlib.sha256(raw).hexdigest())
            manifest = dict(logo=entry, background=entry, heroes={'甲': dict(entry)})
            _, assets = report_assets(root, manifest, ['甲', '乙'])
            self.assertTrue(assets['logo']['uri'].startswith('data:image/png;base64,'))
            self.assertEqual(assets['heroes']['甲']['uri'], assets['logo']['uri'])
            self.assertEqual(assets['heroes']['乙']['uri'], hero_badge('乙'))
            manifest['heroes']['甲']['sha256'] = '0' * 64
            with self.assertRaisesRegex(ValueError, '核验清单不一致'):
                report_assets(root, manifest, ['甲'])
            manifest['heroes']['甲']['file'] = '../missing.png'
            with self.assertRaisesRegex(ValueError, '越过Skill目录'):
                report_assets(root, manifest, ['甲'])
            manifest['background'] = dict(file='missing.webp')
            with self.assertRaisesRegex(ValueError, '缺少背景'):
                report_assets(root, manifest, ['乙'])

    def test_preview_has_audited_teams_and_uses_annual_role_scores(self):
        with tempfile.TemporaryDirectory() as folder:
            result = render_cli(folder, "--preview")
            self.assertEqual(result.returncode, 0, result.stderr)
            report = read_report(folder)
        comparison = report["comparison"]
        ratings = load_ratings(ROOT, report["context"]["snapshot_id"])
        scores = {(r["hero"], r["role"]): r["score"] for r in ratings["heroes"]}
        self.assertEqual(report["presentation"]["match_date"], "2026-10-11")
        self.assertGreater(report["context"]["data_cutoff"], report["presentation"]["match_date"])
        for side in ("blue", "red"):
            team = comparison[side]
            expected = [scores[(hero, role)] for role, hero in team["roles"].items()]
            self.assertEqual(len(expected), 5)
            self.assertEqual(set(team["roles"].values()), set(report["players"][side]))
            self.assertEqual([team["hero_profiles"][h]["strength"] for h in team["roles"].values()], expected)
            self.assertAlmostEqual(team["strength_points"], sum(expected) / 5 * 1.5)
            self.assertEqual(len(team["radar_scores_0_10"]), 6)
            self.assertAlmostEqual(team["total"], sum(team["points"].values()))
            self.assertTrue(team["counter_links"] and team["synergy_links"])
        self.assertTrue(report["assessment"]["common_scenarios"])
        prediction = comparison['score_prediction']
        self.assertNotIn('matchup_win_rate', report)
        self.assertEqual(prediction['weights'], {'indicators':.7, 'judgment':.3})
        self.assertAlmostEqual(prediction['blue_percent_unrounded'],
                               100*comparison['blue']['total']/(comparison['blue']['total']+comparison['red']['total']))
        self.assertEqual(prediction['blue_percent']+prediction['red_percent'],100)
        self.assertTrue(report['presentation']['header_verdict'].startswith('综合判断：'))
        self.assertEqual(report["draft_process"]["game_id"], "KPL2026S3M2W3D1-G2")
        self.assertEqual(report["draft_process"]["status"], "verified")

    def test_new_input_does_not_inherit_demo_ratings_or_teams(self):
        minimal = str(ROOT / "references/data/example-matchup-annual-coach.json")
        with tempfile.TemporaryDirectory() as folder:
            result = render_cli(folder, minimal)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = read_report(folder)
            self.assertEqual(report["presentation"]["red_label"], "北京WB")
            self.assertIsNone(report["comparison"]["red"].get("total"))
            self.assertFalse(report["players"])
            self.assertNotEqual(render_cli(folder, "--preview", minimal).returncode, 0)
            self.assertNotEqual(render_cli(folder).returncode, 0)

    def test_annual_report_omits_the_two_archived_chapters(self):
        legacy = str(ROOT / "references/data/example-matchup-v6-20261031.json")
        cases = [(("--preview",), False),
                 ((legacy, "--snapshot", "2026-10-30-source-through-2026-10-29"), True)]
        with tempfile.TemporaryDirectory() as folder:
            for args, has_appendices in cases:
                with self.subTest(args=args):
                    run = render_cli(folder, *args)
                    self.assertEqual(run.returncode, 0, run.stderr)
                    html = (Path(folder) / "index.html").read_text(encoding="utf-8")
                    for chapter in ("statistics", "evidence"):
                        self.assertEqual(f'href="#{chapter}"' in html, has_appendices)
                        self.assertEqual(f'id="{chapter}"' in html, has_appendices)
                    self.assertNotIn("/*__LEGACY_APPENDICES__*/", html)
