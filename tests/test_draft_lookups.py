import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'references/data'
sys.path.insert(0, str(ROOT / 'scripts'))
from annual_coach_strength import load_ratings, select_snapshot
from query_lineups import game_phases, query, report_draft_process


def read(name):
    return json.loads((DATA / name).read_text(encoding='utf-8-sig'))


class NovemberDraftLookups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.phases = read('annual-bp-phases-20261109.json')
        cls.lineups = read('annual-2026-all-lineups-20261109.json')
        cls.full = read('annual-2026-full-bp-20261109.json')

    def test_every_phase_matches_same_game_and_side(self):
        raw = {g['game_id']: g for g in self.full['games']}
        self.assertEqual({g['game_id'] for g in self.phases['games']}, set(raw))
        for entry in self.phases['games']:
            game = raw[entry['game_id']]
            self.assertEqual(entry['source_url'], game['source_url'])
            for side in ('blue', 'red'):
                self.assertEqual(entry[side + '_team'], game[side]['team'])
                phases = entry['phases']
                if game['mode'] == 'ultimate':
                    self.assertEqual(phases, [])
                    self.assertCountEqual(entry['blind_picks'][side], game[side]['picks'])
                    continue
                self.assertEqual([p['phase'] for p in phases], ['首轮禁用', '首轮选用', '次轮禁用', '末轮选用'])
                self.assertEqual([len(p[side]) for p in phases], [2, 3, 3, 2])
                self.assertCountEqual(phases[0][side] + phases[2][side], game[side]['bans'])
                self.assertCountEqual(phases[1][side] + phases[3][side], game[side]['picks'])

    def test_swapped_api_entries_share_the_first_pick_phase(self):
        record = game_phases(self.phases, '2026102201-G1')
        self.assertEqual(record, game_phases(self.phases, '1054884368_15_1792663236'))
        self.assertEqual(record, game_phases(self.phases, record['game_id']))
        self.assertIn('海月', record['phases'][1]['blue'])
        self.assertIn('夏洛特', record['phases'][1]['red'])
        self.assertNotIn('pick_order', record)
        with self.assertRaises(ValueError):
            game_phases(self.phases, '未完赛小局')
        with self.assertRaises(ValueError):
            game_phases(self.lineups, record['game_id'])

    def test_report_binds_date_mode_and_rosters_to_the_selected_snapshot(self):
        snapshot = select_snapshot(DATA)
        m = read('example-matchup-annual-platinum.json')
        direct = report_draft_process(m, DATA, snapshot)
        self.assertEqual(direct['status'], 'verified')
        self.assertFalse(direct['sides_reversed'])
        self.assertCountEqual(direct['phases'][2]['red'], ['姜子牙', '安琪拉', '小乔'])
        self.assertCountEqual(direct['phases'][3]['red'], ['元流之子·射手', '宫本武藏'])
        without_id = {k: v for k, v in m.items() if k != 'game_id'}
        self.assertEqual(report_draft_process(without_id, DATA, snapshot), direct)
        swapped = report_draft_process({**m, 'blue': m['red'], 'red': m['blue']}, DATA, snapshot)
        self.assertTrue(swapped['sides_reversed'])
        self.assertEqual(swapped['phases'], direct['phases'])
        for invalid in ({**m, 'mode': 'ultimate'}, {**m, 'blue': m['red']},
                        {**m, 'game_id': 'unknown'}, {**m, 'presentation': {'match_date': '2026-10-12'}},
                        {**without_id, 'presentation': {}}):
            self.assertEqual(report_draft_process(invalid, DATA, snapshot)['status'], 'unavailable')
        old = select_snapshot(DATA, '2026-10-30-source-through-2026-10-29')
        self.assertEqual(report_draft_process(m, DATA, old)['status'], 'unavailable')

    def test_report_shows_blind_picks_on_peak_game(self):
        source = next(g for g in self.full['games'] if g['mode'] == 'ultimate')
        m = {'mode': 'ultimate', 'game_id': source['game_id']}
        for side in ('blue', 'red'):
            m[side] = {'roles': {role: hero for hero, role in source[side]['roles'].items()}}
        detail = report_draft_process(m, DATA, select_snapshot(DATA))
        self.assertEqual(detail['status'], 'verified')
        self.assertEqual(detail['phases'], [])
        for side in ('blue', 'red'):
            self.assertCountEqual(detail['blind_picks'][side], source[side]['picks'])

    def test_mirror_appearances_and_unique_games_have_different_denominators(self):
        row = query(self.lineups, ['敖隐'])
        self.assertEqual((row['team_appearances'], row['distinct_games']), (82, 77))
        self.assertEqual(row['n'], row['wins'] + row['losses'])
        self.assertEqual(row['by_mode']['draft']['distinct_games'], 72)
        self.assertEqual(row['by_mode']['ultimate'], {
            'team_appearances': 10, 'distinct_games': 5, 'wins': 5, 'losses': 5, 'win_rate': 0.5})
        mirror = query(self.lineups, ['敖隐'], ['敖隐'])
        self.assertEqual((mirror['n'], mirror['distinct_games']), (10, 5))
        self.assertEqual(mirror['win_rate'], 0.5)
        absent = query(self.lineups, ['未观察英雄'])
        self.assertEqual((absent['n'], absent['distinct_games'], absent['win_rate']), (0, 0, None))

    def test_unknown_winner_is_not_counted_as_a_loss(self):
        sample = {**self.lineups['games'][0], 'winner_team_id': None}
        with self.assertRaisesRegex(ValueError, '胜方'):
            query({'games': [sample]}, [sample['team_a_heroes'][0]['hero']])

    def test_source_labels_match_the_link_granularity(self):
        for snapshot, kind in [('2026-10-30-source-through-2026-10-29', 'event_page'),
                               ('2026-11-09-source-through-2026-11-08', 'official_battle')]:
            result = load_ratings(ROOT, snapshot_id=snapshot)
            hero = next(h for h in result['heroes'] if h['hero'] == '关羽' and h['role'] == '对抗路')
            self.assertEqual(hero['source_kind'], kind)
            self.assertTrue(hero['source_game_id'])
            self.assertLessEqual(hero['source_game_date'], result['cutoff'])
            self.assertEqual('battle_id=' in hero['source_url'], kind == 'official_battle')

    @unittest.skipUnless(shutil.which('node'), '此项模板交互校验需要 Node')
    def test_missing_dimensions_are_grouped_and_known_evidence_remains_visible(self):
        template = (ROOT / 'assets/templates/annual-report.html').read_text(encoding='utf8')
        program = template.split('<script>\n', 1)[1].split('const P=D.presentation', 1)[0]
        dimensions = [{'key': 'counter', 'title': '克制', 'pending': True},
                      {'key': 'engage', 'title': '开团', 'pending': True},
                      {'key': 'sidelane', 'title': '带线', 'pending': True}]
        payload = {'comparison': {'blue': {'dimensions': {'counter': {'evidence': [{'claim': '蓝方已给出的条件'}]}}},
                                  'red': {'dimensions': {}}},
                   'context': {}, 'assets': {'heroes': {}}, 'presentation': {},
                   'assessment': {'dimension_readout': dimensions}}
        document = 'const window={};const document={getElementById:k=>k==="report-data"?{textContent:' + json.dumps(json.dumps(payload)) + '}:{}};\n'
        node = subprocess.run(['node'], input=document + program + '\nconsole.log(dimensionReadout());',
                              text=True, encoding='utf8', capture_output=True)
        self.assertEqual(node.returncode, 0, node.stderr)
        self.assertEqual(node.stdout.count('待评维度'), 1)
        self.assertIn('开团 · 带线', node.stdout)
        self.assertIn('蓝方已给出的条件', node.stdout)


if __name__ == '__main__':
    unittest.main()
