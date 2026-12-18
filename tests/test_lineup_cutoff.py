"""组合查询与逐局评分使用同一赛前边界，选人核对和分路核对各自留证。"""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'references/data'
sys.path.insert(0, str(ROOT / 'scripts'))

from annual_coach_strength import ROLES, load_ratings, select_snapshot
import query_lineups as lineups


def read(filename):
    return json.loads((DATA / filename).read_text(encoding='utf-8-sig'))


class LineupCutoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = select_snapshot(DATA)
        cls.rows = read(cls.snapshot['lineups'])['games']
        cls.old = '2026-10-30-source-through-2026-10-29'

    def cli(self, *args, invalid=False):
        result = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(ROOT / 'scripts/query_lineups.py'), *args],
                                text=True, encoding='utf8', capture_output=True)
        if invalid:
            self.assertEqual(result.returncode, 2)
            self.assertNotIn('Traceback', result.stderr)
            self.assertEqual(result.stdout, '')
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_date_excludes_whole_day_before_all_aggregations(self):
        day = '2026-11-08'
        selected = [g for g in self.rows if g['date'] < day]
        expected = lineups.query({'games': selected}, ['敖隐'])
        result = self.cli('--heroes', '敖隐', '--before-date', day)
        self.assertEqual({k: result[k] for k in expected}, expected)
        ratings = load_ratings(ROOT, before_date=day)
        self.assertEqual(result['games_in_source'], ratings['games'])
        for key in ('cutoff', 'snapshot_id', 'source_cutoff', 'before_date', 'effective_scope', 'scope_id'):
            self.assertEqual(result[key], ratings[key])

    def test_first_day_only_earlier_same_series_and_aliases_match(self):
        first = next(g for g in self.rows if g['game_id'] == 'KPL2026S3M1W1D1-G1')
        heroes = [h['hero'] for h in first['team_a_heroes'][:2]]
        versus = [first['team_b_heroes'][0]['hero']]
        canonical = 'KPL2026S3M1W1D1-G2'
        expected = lineups.query_snapshot(heroes, versus, before_game=canonical)
        self.assertEqual(expected['games_in_source'], 1)
        self.assertEqual([g['game_id'] for g in expected['records']], [first['game_id']])
        for alias in ('2026100201-G2', '1054884368_37_1790922838'):
            result = self.cli('--heroes', *heroes, '--versus', *versus, '--before-game', alias)
            self.assertEqual(result, expected)

    def test_ultimate_target_keeps_only_earlier_drafts(self):
        alias = '48251408_120_1794143879'
        result = lineups.query_snapshot(['敖隐'], before_game=alias)
        self.assertEqual(result['before_game'], '2026110801-G7')
        self.assertEqual(result['games_in_source'], load_ratings(ROOT, before_game=alias)['games'])
        self.assertEqual(set(result['by_mode']), {'draft'})
        self.assertEqual(result['records'], lineups.query({'games': self.rows}, ['敖隐'])['records'])

    def test_snapshot_is_a_ceiling_and_legacy_file_query_still_works(self):
        old = select_snapshot(DATA, self.old)
        args = ['--heroes', '敖隐', '--snapshot', self.old, '--before-date', '2026-11-08']
        result = self.cli(*args)
        self.assertEqual(result, self.cli(DATA / old['lineups'], *args))
        self.assertEqual(result['games_in_source'], old['draft_games'])
        self.assertEqual(result['cutoff'], old['last_completed_date'])
        self.assertEqual(result['source_snapshot_id'], self.old)
        legacy = self.cli(DATA / self.snapshot['all_lineups'], '--heroes', '敖隐')
        self.assertIn('ultimate', legacy['by_mode'])
        game = self.cli('--game', '2026100201-G2', '--snapshot', self.snapshot['id'])
        self.assertEqual(game['game_id'], 'KPL2026S3M1W1D1-G2')

    def test_invalid_cutoffs_and_mismatched_files_do_not_return_full_data(self):
        args = ['--heroes', '敖隐']
        date = ['--before-date', '2026-11-08']
        for invalid in (['--before-date', '20261108'], ['--before-date', ''], ['--before-date', '2026-10-02'],
                        ['--before-game', ''], ['--before-game', '2026110801-G8'],
                        ['--before-game', '2026100201-G1'], ['--snapshot', 'missing'],
                        ['--snapshot', self.old, '--before-game', '2026110801-G7'],
                        [*date, '--before-game', '2026110801-G7']):
            with self.subTest(invalid=invalid):
                self.cli(*args, *invalid, invalid=True)
        self.cli('--game', '2026100201-G2', *date, invalid=True)
        self.cli(DATA / self.snapshot['all_lineups'], *args, *date, invalid=True)
        self.cli(DATA / self.snapshot['lineups'], *args, '--snapshot', self.old, invalid=True)

    def test_corrupt_game_metadata_is_rejected_even_with_correct_count(self):
        original = lineups._registered_document

        def mismatched(folder, snapshot, key, source=None):
            doc = original(folder, snapshot, key, source)
            if key == 'lineups':
                doc['games'][0]['round'] += 1
            return doc

        with patch.object(lineups, '_registered_document', mismatched), self.assertRaisesRegex(ValueError, '小局不符'):
            lineups.query_snapshot(['敖隐'], before_game='2026100201-G2')

    def test_changed_registered_files_fail_digest_check_before_use(self):
        original = Path.read_bytes
        m = read('example-matchup-annual-platinum.json')
        for key in ('lineups', 'draft_phases', 'draft_bp'):
            def altered(path):
                return original(path) + (b' ' if path.name == self.snapshot[key] else b'')

            with self.subTest(key=key), patch.object(Path, 'read_bytes', altered):
                if key == 'lineups':
                    with self.assertRaisesRegex(ValueError, '校验'):
                        lineups.query_snapshot(['敖隐'], before_date='2026-11-08')
                else:
                    report = lineups.report_draft_process(m, DATA, self.snapshot)
                    self.assertEqual(report['status' if key == 'draft_phases' else 'role_status'], 'unavailable')

    def test_same_picks_do_not_verify_swapped_roles_on_either_side(self):
        m = read('example-matchup-annual-platinum.json')
        for reverse in (False, True):
            sample = {**m, 'blue': m['red'], 'red': m['blue']} if reverse else m
            report = lineups.report_draft_process(sample, DATA, self.snapshot)
            self.assertEqual(report['role_status'], 'verified')
            roles = dict(sample['blue']['roles'])
            roles['中路'], roles['打野'] = roles['打野'], roles['中路']
            changed = {**sample, 'blue': {'roles': roles}}
            conflict = lineups.report_draft_process(changed, DATA, self.snapshot)
            self.assertEqual(conflict['status'], 'verified')
            self.assertEqual(conflict['role_status'], 'conflict')
            self.assertEqual(conflict['sides_reversed'], reverse)
            self.assertEqual(conflict['phases'], report['phases'])
            self.assertCountEqual(conflict['role_conflicts'], [
                {'side': 'blue', 'hero': roles[a], 'input_role': a, 'recorded_role': b}
                for a, b in [('中路', '打野'), ('打野', '中路')]])

    def test_unknown_roles_remain_unverified_and_ultimate_has_its_own_source(self):
        for key, expected in [('draft_bp', 'unavailable'), ('ultimate_bp', 'verified')]:
            games = read(self.snapshot[key])['games']
            source = next(g for g in games if key == 'ultimate_bp' or any(
                None in g[s]['roles'].values() for s in ('blue', 'red')))
            m = {'mode': source['mode'], 'game_id': source['game_id']}
            for side in ('blue', 'red'):
                roles = source[side]['roles']
                unknown = iter(sorted(set(ROLES) - set(roles.values())))
                m[side] = {'roles': {roles.get(h) or next(unknown): h for h in source[side]['picks']}}
            report = lineups.report_draft_process(m, DATA, self.snapshot)
            self.assertEqual(report['status'], 'verified')
            self.assertEqual(report['role_status'], expected)
            missing = {**self.snapshot, key: None}
            self.assertEqual(lineups.report_draft_process(m, DATA, missing)['role_status'], 'unavailable')


if __name__ == '__main__':
    unittest.main()
