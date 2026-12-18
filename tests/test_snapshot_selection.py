import copy
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from report_provenance import build_context
from render_report import render

def fixture():
    data=json.loads((ROOT/'references/data/example-matchup-v6-20261031.json').read_text(encoding='utf8'))
    data['statistics_snapshot']='2026-10-30-source-through-2026-10-29'
    return data

def fresh():
    data=fixture()
    data.pop('statistics_snapshot',None)
    data['formula_version']='kpl-bp-v6-20261031'
    data['assessment'].pop('legacy_audit',None)
    for side in ('blue','red'):
        data[side].pop('hero_profiles',None)
        data[side].pop('dimensions',None)
    return data

class SnapshotSelectionTests(unittest.TestCase):
    def test_new_bp_defaults_to_annual_scores_without_inheriting_old_scores(self):
        from annual_coach_strength import load_ratings, VERSION_COACH
        from score_bp import compare
        data=fresh()
        expected=load_ratings(ROOT)
        lookup={(r['hero'],r['role']):r for r in expected['heroes']}
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'current.html'
            render(data,path,skill_dir=ROOT)
            html=path.read_text(encoding='utf8')
            payload=json.loads(re.search(r'<script id="report-data" type="application/json">(.*?)</script>',html,re.S).group(1))
            self.assertEqual(payload['comparison']['formula_version'],VERSION_COACH)
            self.assertEqual(payload['context']['normal_games'],expected['games'])
            self.assertNotIn('strength_research',payload)
            self.assertNotIn('fixedHalfEvidence',html)
            for side in ('blue','red'):
                for role,h in data[side]['roles'].items():
                    self.assertEqual(payload['comparison'][side]['hero_profiles'][h]['strength'],lookup.get((h,role),{}).get('score'))
                self.assertNotIn('total',payload['comparison'][side])
            self.assertEqual(payload['comparison'],compare(data,ROOT))

    def test_latest_and_explicit_history_keep_distinct_dates_and_counts(self):
        from annual_coach_strength import load_ratings
        expected=load_ratings(ROOT)
        current=build_context(fresh(),ROOT)
        old=build_context(fixture(),ROOT)
        self.assertEqual((current['data_cutoff'],current['normal_games'],current['ultimate_games']),
                         (expected['cutoff'],expected['games'],expected['ultimate_games']))
        self.assertEqual((old['data_cutoff'],old['normal_games'],old['ultimate_games']),('2026-10-29',177,2))
        self.assertEqual((old['heroes']['red']['宫本武藏']['picks'],old['heroes']['red']['宫本武藏']['wins']),(3,0))
        self.assertTrue(current['is_latest_snapshot'])
        self.assertFalse(old['is_latest_snapshot'])

    def test_unknown_or_empty_snapshot_is_rejected_in_both_entry_points(self):
        from score_bp import compare
        for value in ('missing-snapshot','',0):
            for entry in (build_context,compare):
                with self.subTest(value=value,entry=entry.__name__),self.assertRaises(ValueError):
                    entry({**fresh(),'statistics_snapshot':value},ROOT)

    def test_stale_explicit_historical_counts_are_rejected(self):
        data=fixture()
        data['red']['hero_profiles']['宫本武藏']['kpl_role_games']=999
        with self.assertRaises(ValueError):build_context(data,ROOT)

    def test_retired_research_switch_cannot_attach_current_data_to_history(self):
        data=fixture();data['include_strength_research']=True
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'historical.html'
            render(data,path,skill_dir=ROOT)
            payload=json.loads(re.search(r'<script id="report-data" type="application/json">(.*?)</script>',path.read_text(encoding='utf8'),re.S).group(1))
            self.assertNotIn('strength_research',payload)
            self.assertEqual(payload['context']['normal_games'],177)
            self.assertEqual(payload['comparison']['formula_version'],data['formula_version'])

if __name__=='__main__':unittest.main()
