"""个人分仅在查分时展示。整届快照与淘汰赛独立，不能把未出场当作零分。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from annual_coach_strength import opportunity_check, rate_position
from playoffs import individual


def score(row):
    return row['sensitivity']['opportunity']


class IndividualTests(unittest.TestCase):
    def test_one_game_and_no_pregame_evidence(self):
        with self.assertRaises(ValueError):
            individual(None, before_game='2026102701-G1')
        with self.assertRaises(ValueError):
            individual(None, before_game='2026110801-G7')
        with self.assertRaises(ValueError):
            individual(None, before_game='2026101101-G2')
        data = individual(None, before_game='2026102701-G2')
        self.assertEqual((data['games'], len(data['heroes'])), (1, 10))
        for row in data['heroes']:
            self.assertEqual((row['score'], score(row)['score']), (10, 8))
            self.assertEqual(row['sensitivity']['missing'], 1)
            self.assertIsNone(score(row)['minimum'])
            self.assertIsNone(score(row)['maximum'])
            self.assertIsNone(score(row)['max_change'])

    def test_bans_do_not_create_role(self):
        data = individual(None, before_game='2026102701-G2', hero='鲁班大师', role='游走')
        self.assertEqual(data['hero_totals']['鲁班大师']['effective_bans'], 1)
        self.assertIsNone(data['score'])
        self.assertEqual(data['heroes'], [])

    def test_exhaustion_does_not_weaken_unavailable_hero(self):
        before, after = [individual(None, before_game='2026102701-G'+str(i),
                                    hero='赵云', role='打野')['heroes'][0] for i in (4, 5)]
        self.assertEqual((before['score'], after['score']), (9.8, 9.7))
        self.assertEqual(score(before)['score'], score(after)['score'])
        self.assertEqual(score(after)['exhausted']-score(before)['exhausted'], 1)

    def test_role_share_and_effective_bans_only(self):
        total = dict(all_picks=4, eligible=9, effective_bans=2, released=6, bp_games=7, bans=3)
        row = rate_position(total, dict(picks=1, wins=1), 10, 1, 6)
        adj = opportunity_check(row, 10)
        self.assertAlmostEqual(adj['ban_share'], .625/1.625)
        self.assertAlmostEqual(adj['priority'], 1.625/10.5)
        self.assertAlmostEqual(adj['eligible_pick_rate'], 1/9)
        self.assertEqual(row['win_adjustment'], 0)
        self.assertEqual(row['pick_rate'], .1)

    def test_threshold_and_both_gates_are_preserved(self):
        total = dict(all_picks=20, eligible=40, effective_bans=0, released=40, bp_games=20)
        def corrected(wins, rank):
            return opportunity_check(rate_position(total, dict(picks=20, wins=wins), 40, rank, 6), 40)
        self.assertEqual(corrected(20, 3), corrected(0, 3))
        self.assertAlmostEqual(corrected(20, 2)['score']-corrected(0, 2)['score'], .25)

    def test_full_playoffs_and_filtered_final(self):
        all_rows = individual(None)
        self.assertEqual((all_rows['games'], len(all_rows['heroes'])), (79, 84))
        data = {r['hero']: r for r in all_rows['heroes'] if r['role']=='游走'}
        r = data['鲁班大师']
        self.assertEqual((r['picks'], r['effective_bans'], r['score'], score(r)['score']),
                         (4, 74, 9.4, 9.36))
        self.assertAlmostEqual(score(r)['ban_share'], 92.5/96.5)
        self.assertEqual((score(r)['minimum'], score(r)['maximum']), (9.35, 9.39))
        cutoff = '2026111401-G6'
        target = individual(None, before_game=cutoff, hero='沈梦溪', role='中路')
        whole = individual(None, before_game=cutoff)
        self.assertEqual(target['games'], 78)
        self.assertEqual(target['heroes'], [v for v in whole['heroes']
                                           if v['hero']=='沈梦溪' and v['role']=='中路'])
        self.assertEqual(len(target['heroes']), 1)
        self.assertEqual(target['heroes'][0]['role_pool'], len([v for v in whole['heroes'] if v['role']=='中路']))
