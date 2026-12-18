"""赛前身份、单系列敏感性、实战对照和无损压缩回归。"""
import copy
import gzip
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'references/data'
sys.path.insert(0,str(ROOT/'scripts'))
from annual_coach_strength import load_ratings,matchup_ratings,select_snapshot,game_aliases,read_games
from score_bp import compare,build_score_prediction,CAPS,GAP_MODEL
from report_provenance import build_context
from playoffs import replay, project, source, playoff_comparison, summarize


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.m=json.loads((DATA/'example-matchup-annual-platinum.json').read_bytes())

    def test_g2_cannot_read_itself_using_g3_or_later_day(self):
        for entry in (compare,build_context):
            for conflict in [dict(before_game='2026101101-G3'),dict(before_date='2026-10-12')]:
                with self.assertRaises(ValueError):entry({**self.m,**conflict},ROOT)
            valid=entry({**self.m,'before_game':'2026101101-G2'},ROOT)
            self.assertEqual(valid['before_game_number'],2)
            self.assertEqual(valid['before_game_date'],'2026-10-11')

    def test_registered_identity_resolves_before_totals_new_only(self):
        data=read_games(DATA,select_snapshot(DATA),'draft_bp')
        game=next(g for g in data['games'] if self.m['game_id'] in game_aliases(g))
        m={**self.m,'prediction_model':GAP_MODEL}
        automatic=matchup_ratings(m,ROOT)
        self.assertEqual(automatic['games'],88)
        self.assertEqual(automatic,matchup_ratings({**m,'before_game':game['game_id']},ROOT))
        self.assertNotIn(game['game_id'],[r['source_game_id'] for r in automatic['heroes']])
        self.assertEqual(matchup_ratings(self.m,ROOT)['games'],232)
        self.assertEqual(matchup_ratings({**m,'blue':m['red'],'red':m['blue']},ROOT),automatic)
        m.pop('game_id')
        self.assertEqual(matchup_ratings(m,ROOT)['before_date'],'2026-10-11')

    def test_wrong_lane_mode_date_and_id_are_rejected(self):
        m={**self.m,'prediction_model':GAP_MODEL}
        bad=copy.deepcopy(m)
        roles=bad['blue']['roles']
        roles['中路'],roles['游走']=roles['游走'],roles['中路']
        for d in (bad,{**m,'mode':'ultimate'},{**m,'game_id':'bad'},
                  {**m,'prediction_as_of':'2026-11-14'},{**m,'before_game':'2026101101-G1'}):
            with self.assertRaises(ValueError):matchup_ratings(d,ROOT)

    def test_stability_uses_same_boundary_and_never_fills_missing(self):
        x=load_ratings(ROOT,before_game='2026100201-G2',stability=True)
        self.assertEqual(len(x['heroes']),10)
        for r in x['heroes']:
            self.assertEqual(r['sensitivity']['missing'],1)
            self.assertIsNone(r['sensitivity']['minimum'])
            self.assertIsNone(r['sensitivity']['max_change'])
        y=load_ratings(ROOT,stability=True)
        self.assertEqual(len(y['heroes']),98)
        self.assertEqual(sum(bool(h['sensitivity']['missing']) for h in y['heroes']),11)
        self.assertEqual(sum(h['sensitivity']['low_sample'] for h in y['heroes']),25)
        self.assertEqual(sum(bool(h['sensitivity']['gate_changes']) for h in y['heroes']),2)
        self.assertEqual([{k:v for k,v in h.items() if k!='sensitivity'} for h in y['heroes']],load_ratings(ROOT)['heroes'])

    def test_sensitive_axis_never_overwrites_direction(self):
        pts={k:v*.6 for k,v in CAPS.items()}
        data={'blue':{'points':{**pts,'counter':10,'synergy':5}},'red':{'points':pts}}
        out=build_score_prediction(data,model=GAP_MODEL)
        self.assertEqual(out['favored_side'],'blue')
        self.assertEqual([k['key'] for k in out['sensitive_dimensions']],['counter'])
        self.assertEqual(out['sensitive_dimensions'][0]['outcome'],'reversed')
        data['blue']['points']['counter']=None
        self.assertNotIn('sensitive_dimensions',build_score_prediction(data,model=GAP_MODEL))

    def test_only_pregame_input_and_valid_postseason_ids(self):
        games=source()
        self.assertEqual(len(games),73)
        target=project(games[-1])
        self.assertNotIn('winner',target)
        with self.assertRaises(ValueError):playoff_comparison(target,games)
        for wrong in ('2026101101-G2','2026110801-G7','missing'):
            with self.assertRaises(ValueError):replay(wrong)
        a=playoff_comparison(target,games[:-1])
        target['blue'],target['red']=target['red'],target['blue']
        b=playoff_comparison(target,games[:-1])
        self.assertAlmostEqual(a['blue'],b['red'])
        self.assertEqual(a['omitted_roles'],b['omitted_roles'])

    def test_uncalled_rows_do_not_improve_target(self):
        yes=dict(hit=True,favored_side='blue',blue=.6,winner='blue')
        tie=dict(hit=None,favored_side=None,blue=.5,winner='red')
        missing=dict(hit=None,favored_side=None,blue=None,winner='red')
        result=summarize([yes,yes,tie,missing])
        self.assertEqual(result['hit_rate'],1)
        self.assertEqual(result['probability_rows'],3)
        self.assertFalse(result['reaches_70_percent'])
        self.assertTrue(summarize([yes]*7+[tie]*3)['reaches_70_percent'])

    def test_playoffs_only_never_uses_earlier_stages_or_fills_unseen_lanes(self):
        first=replay('2026102701-G1')
        self.assertEqual(first['background_games'],0)
        self.assertIsNone(first['blue'])
        self.assertIsNone(first['favored_side'])
        fourth=replay('2026110801-G4')
        self.assertEqual(fourth['background_games'],70)
        self.assertEqual(len(fourth['pairs']),3)
        self.assertEqual(fourth['favored_side'],'blue')
        self.assertAlmostEqual(fourth['blue'],.5066,places=4)
        self.assertNotIn('team_blue',fourth)

    def test_flip_is_retained_without_rewriting_direction(self):
        case=replay('2026110701-G4',stability=True)
        self.assertEqual(case['favored_side'],'blue')
        self.assertEqual(case['sensitivity']['series'],12)
        self.assertEqual(len(case['sensitivity']['changes']),2)

    def test_historical_gzip_verified_both_ways(self):
        entries=json.loads((DATA/'manifest.json').read_bytes())['files']
        compressed=[e for e in entries if e['file'].endswith('.gz')]
        self.assertEqual(len(compressed),2)
        for entry in compressed:
            raw=(DATA/entry['file']).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),entry['sha256'])
            original=gzip.decompress(raw)
            self.assertEqual(hashlib.sha256(original).hexdigest(),entry['uncompressed_sha256'])
            self.assertEqual(len(original),entry['uncompressed_bytes'])
            self.assertIn('heroes',json.loads(original))
