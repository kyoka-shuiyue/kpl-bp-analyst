"""2026 年总季后赛实战方向。固定 79 局，禁止偷看当局、未来和同档缺失信息。"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from playoff_context import dataset, draft, forecast, track_context, replay_context, selection_control


class ContextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.games = dataset()
        cls.result = track_context(cls.games)

    def test_all_games_decide_threshold(self):
        s = self.result['all_games']
        self.assertEqual((s['games'],s['hits'],s['misses'],s['undecided']), (79,56,21,2))
        self.assertEqual(s['tie_blue_hits'],58)
        self.assertEqual(self.result['minimum_hits'],56)
        self.assertTrue(self.result['reaches_70_percent'])
        self.assertEqual(self.result['early']['hits'],40)
        self.assertEqual(self.result['late']['hits'],16)
        self.assertEqual([r['background_games'] for r in self.result['games']],list(range(79)))

    def test_no_cherry_picking(self):
        for subset in (self.games[-22:],self.games[:-1]+self.games[:1],self.games[::-1]):
            with self.assertRaises(ValueError):
                track_context(subset)

    def test_cold_start_does_not_invent_mid_score(self):
        first = forecast(draft(self.games[0]),[])
        self.assertEqual(first['mid_scores'],[None,None])
        self.assertEqual(first['components_100'],dict(switch=0,cross_pool=0,farm_order=-100,
                                                      mid_gap=0,response=0))
        self.assertNotIn('winner',first)
        self.assertEqual(first['favored_side'],'red')

    def test_no_labels_or_incomplete_history(self):
        with self.assertRaises(ValueError):
            forecast(self.games[0],[])
        with self.assertRaises(ValueError):
            forecast(draft(self.games[4]),self.games[1:4])
        for wrong in (self.games[:5],self.games[:4]+self.games[7:8]):
            with self.assertRaises(ValueError):
                forecast(draft(self.games[4]),wrong)
        old = copy.deepcopy(self.games[:4])
        old[0]['stage']='擂台赛'
        with self.assertRaises(ValueError):
            forecast(draft(self.games[4]),old)

    def test_alias_and_final_with_prior_finals(self):
        for tag in ('2026111401-G6',self.games[-1]['source_url'].split('=')[-1]):
            self.assertEqual(replay_context(tag,self.games)['background_games'],78)
        for tag in ('2026102601-G1','2026111401-G7'):
            with self.assertRaises(ValueError):
                replay_context(tag,self.games)

    def test_targets_and_future_labels_cannot_change_calls(self):
        for index in (0,4,22,47,57,73,78):
            changed = copy.deepcopy(self.games)
            for g in changed[index:]:
                g['winner']='red' if g['winner']=='blue' else 'blue'
            tag = changed[index]['game_id']
            self.assertEqual(replay_context(tag,changed),replay_context(tag,self.games))

    def test_no_double_pick_order(self):
        g = draft(self.games[0])
        original = forecast(g,[])
        for win in g['pick_windows']:
            win.reverse()
        self.assertEqual(original,forecast(g,[]))
        g['pick_windows'][0],g['pick_windows'][3] = g['pick_windows'][3],g['pick_windows'][0]
        with self.assertRaises(ValueError):
            forecast(g,[])

    def test_unknown_role_and_missing_window_fail(self):
        g = draft(self.games[0])
        g['blue']['roles'][next(iter(g['blue']['roles']))]=None
        with self.assertRaises(ValueError):
            forecast(g,[])
        g = draft(self.games[0])
        g['pick_windows'].pop()
        with self.assertRaises(ValueError):
            forecast(g,[])

    def test_series_reuse_and_change_of_side(self):
        game = replay_context('2026110101-G3',self.games)
        self.assertEqual(game['components_100']['cross_pool'],-300)
        self.assertEqual(game['components_100']['switch'],100)
        self.assertEqual(game['components_100']['response'],100)
        self.assertEqual(game['margin_100'],-180)
        self.assertEqual(game['favored_side'],'red')

    def test_ties_are_not_hits(self):
        for i in (16,46):
            r = self.result['games'][i]
            self.assertEqual(r['margin_100'],0)
            self.assertIsNone(r['favored_side'])
            self.assertFalse(r['hit'])

    def test_selection_is_locked_at_series_start(self):
        rows = copy.deepcopy(self.result['games'])
        baseline = selection_control(rows)
        self.assertEqual(baseline['hits'],48)
        for row in rows[57:]:
            row['winner']='red' if row['winner']=='blue' else 'blue'
        other = selection_control(rows)
        self.assertEqual([r['active'] for r in baseline['rounds'][:11]],
                         [r['active'] for r in other['rounds'][:11]])

    def test_immutable_input(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'wrong.json'
            path.write_text(json.dumps(dict(games=self.games[:-1])),encoding='utf8')
            with self.assertRaises(ValueError):
                dataset(path)

    def test_stability_keeps_this_series(self):
        case = replay_context('2026110301-G6',self.games,True)
        self.assertEqual(case['sensitivity']['completed_series'],7)
        self.assertEqual(len(case['sensitivity']['changes']),2)
