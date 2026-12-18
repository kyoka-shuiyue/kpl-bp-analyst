import copy
import json
import re
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from annual_coach_strength import VERSION_COACH, load_ratings
from role_rankings import build_rankings, render_rankings
from public_assets import hero_badge


def sample(hero, score, picks, role='打野', rank=1):
    return dict(hero=hero, score=score, picks=picks, role=role, role_rank=rank)


class RoleRankingsTests(unittest.TestCase):
    def test_strength_not_pick_count_sort_and_competition_ties(self):
        raw=dict(method=VERSION_COACH, heroes=[sample('甲',8.1,90),sample('乙',9,4,rank=3),sample('丙',8.1,30),sample('丁',7,2)])
        original=copy.deepcopy(raw)
        rows=build_rankings(raw)['roles']['打野']
        self.assertEqual([r['hero'] for r in rows],['乙','甲','丙','丁'])
        self.assertEqual([r['rank'] for r in rows],[1,2,2,4])
        self.assertEqual(rows[0]['pick_count_rank'],3)
        self.assertTrue(rows[0]['low_sample'])
        self.assertEqual(raw,original)

    def test_display_rounding_controls_ties_without_flooring_absent_data(self):
        result=build_rankings(dict(method=VERSION_COACH,heroes=[sample('甲',8.125,5),sample('乙',8.13,2),sample('丙',None,0)]))
        self.assertEqual([r['rank'] for r in result['roles']['打野']],[1,1])
        self.assertEqual(result['roles']['打野'][0]['score'],8.13)
        self.assertFalse(result['roles']['打野'][0]['low_sample'])
        self.assertIsNone(result['unranked'][0]['rank'])
        self.assertIsNone(result['unranked'][0]['score'])

    def test_multi_role_keeps_independent_strength_and_samples(self):
        rows=[sample('甲',9,10),sample('甲',7,1,'中路')]
        result=build_rankings(dict(method=VERSION_COACH,heroes=rows))
        self.assertEqual(result['roles']['中路'][0]['score'],7)
        self.assertEqual(result['roles']['打野'][0]['score'],9)
        self.assertEqual(len(result['roles']),5)

    def test_unbanned_rate_uses_actual_bans_and_role_specific_appearances(self):
        rows = [dict(sample('甲', 8, picks, role), bans=40, effective_bans=25,
                     all_picks=30, bp_rate=.7, released=49)
                for role, picks in [('打野', 28), ('中路', 2)]]
        result = build_rankings(dict(method=VERSION_COACH, games=100, heroes=rows))
        for source in rows:
            row = result['roles'][source['role']][0]
            self.assertEqual(row['unbanned_games'], 60)
            self.assertEqual(row['unbanned_pick_rate'], source['picks'] / 60)
            self.assertEqual(row['bp_rate'], .7)

    def test_zero_unbanned_games_and_missing_counts(self):
        for games, bans, picks, expected in [(10, 10, 0, (0, None)), (10, 2, 0, (8, 0)),
                                              (0, 0, 0, (0, None)), (10, None, 0, (None, None)),
                                              (10, 2, None, (8, None))]:
            with self.subTest(games=games, bans=bans, picks=picks):
                source = dict(sample('甲', None, picks), bans=bans)
                result = build_rankings(dict(method=VERSION_COACH, games=games, heroes=[source]))
                row = result['unranked'][0]
                self.assertEqual((row['unbanned_games'], row['unbanned_pick_rate']), expected)

    def test_impossible_appearance_counts_fail(self):
        for bans, picks in [(11, 0), (-1, 1), (9, 2)]:
            with self.subTest(bans=bans, picks=picks), self.assertRaises(ValueError):
                build_rankings(dict(method=VERSION_COACH, games=10, heroes=[dict(sample('甲', 8, picks), bans=bans)]))

    def test_rejects_wrong_method_duplicates_and_invalid_numbers(self):
        with self.assertRaises(ValueError):
            build_rankings(dict(method='historical-k',heroes=[]))
        for rows in [[sample('甲',8,2)]*2,[sample('甲',float('nan'),2)],[sample('甲',True,2)],[sample('甲',11,2)],[sample('甲',8,-1)]]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                build_rankings(dict(method=VERSION_COACH,heroes=rows))

    def test_real_snapshot_preserves_every_main_score_and_count(self):
        ratings=load_ratings(ROOT)
        ranked=build_rankings(ratings)
        source={(r['hero'],r['role']):(r['score'],r['picks'],r['wins']) for r in ratings['heroes']}
        actual={(r['hero'],r['role']):(r['score'],r['picks'],r['wins']) for rows in ranked['roles'].values() for r in rows}
        self.assertEqual(actual,source)
        self.assertEqual(list(map(len,ranked['roles'].values())),[19,22,18,18,21])
        self.assertEqual(ranked['context']['cutoff'],'2026-11-08')
        aoyin = next(r for r in ranked['roles']['发育路'] if r['hero'] == '敖隐')
        self.assertEqual((aoyin['picks'], aoyin['bans'], aoyin['unbanned_games']), (72, 64, 168))
        self.assertEqual(aoyin['unbanned_pick_rate'], 72 / 168)
        self.assertEqual(aoyin['bp_rate'], 136 / 232)
        self.assertNotIn(aoyin['unbanned_pick_rate'], (aoyin['open_pick_rate'], aoyin['pick_rate']))
        for rows in ranked['roles'].values():
            self.assertEqual([r['score'] for r in rows],sorted([r['score'] for r in rows],reverse=True))

    def test_historical_boundary_uses_same_prior_only_ratings(self):
        ratings=load_ratings(ROOT,before_date='2026-11-08')
        result=build_rankings(ratings)
        self.assertEqual(result['context']['games'],226)
        for rows in result['roles'].values():
            for row in rows:
                self.assertEqual(row['unbanned_games'], 226 - row['bans'])
                self.assertEqual(row['unbanned_pick_rate'], row['picks'] / (226 - row['bans']))
        self.assertTrue(all(r['source_game_date']<'2026-11-08' for rows in result['roles'].values() for r in rows))

    def test_standalone_html_and_json_share_real_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            html,jsonfile=Path(directory)/'report.html',Path(directory)/'data.json'
            info=render_rankings(html,jsonfile,ROOT)
            text=html.read_text(encoding='utf8')
            raw=re.search(r'<script\b(?=[^>]*\bid="ranking-data")[^>]*>(.*?)</script>',text,re.S).group(1)
            data=json.loads(raw)
            self.assertEqual(data['roles'],json.loads(jsonfile.read_text(encoding='utf8'))['roles'])
            heroes = {row['hero'] for rows in data['roles'].values() for row in rows}
            self.assertEqual(heroes, set(data['assets']['heroes']))
            missing = sorted(name for name in heroes if data['assets']['heroes'][name] == hero_badge(name))
            self.assertEqual(info['missing_avatars'], missing)
            self.assertEqual(data['roles'], json.loads((ROOT/'references/role-strength-rankings.json').read_text(encoding='utf8'))['roles'])
            self.assertNotIn('__RANKING_DATA__',text)
            self.assertTrue(all(uri.startswith('data:image/') for uri in data['assets']['heroes'].values()))


if __name__=='__main__':
    unittest.main()
