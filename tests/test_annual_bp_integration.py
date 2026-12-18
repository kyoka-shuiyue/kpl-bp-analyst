"""真实年总快照接入正常BP入口的回归测试。"""
import copy
import json
import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from annual_coach_strength import load_ratings, VERSION_COACH
from score_bp import compare, test_matchup as old_matchup
from test_snapshot_selection import fresh

class AnnualBPIntegrationTests(unittest.TestCase):
    def test_default_and_explicit_version_ignore_hand_entered_strength(self):
        data=fresh();data.pop('formula_version')
        first=compare(data,ROOT)
        data['formula_version']=VERSION_COACH
        for side in ('blue','red'):
            data[side]['hero_profiles']={h:{'role':role,'strength':-999,'damage':999,
                'mechanism_factors':{'role_execution':999},'kpl_role_games':999,'pure_strength':{'anchor':10}}
                for role,h in data[side]['roles'].items()}
        data['include_strength_research']=True
        self.assertEqual(compare(data,ROOT),first)
        self.assertFalse(any('probability' in key or 'estimate_percent' in key for key in first))

    def test_complete_dimensions_recompute_strength_axis_and_total(self):
        data=fresh();data['formula_version']=VERSION_COACH
        dimensions=old_matchup()['blue']['dimensions']
        for side in ('blue','red'):
            data[side]['dimensions']=copy.deepcopy(dimensions)
            data[side]['dimensions']['strength']={'parts':{'role_strength':999},'evidence':[{'claim':'旧基础分不得复用'}]}
        result=compare(data,ROOT)
        for side in ('blue','red'):
            team=result[side]
            scores=[p['strength'] for p in team['hero_profiles'].values()]
            self.assertTrue(all(v is not None for v in scores))
            self.assertAlmostEqual(team['strength_points'],sum(scores)/5*1.5)
            self.assertAlmostEqual(team['total'],59.5+team['strength_points'])
            self.assertNotIn('旧基础分',json.dumps(team,ensure_ascii=False))

    def test_unknown_hero_position_has_no_score_and_no_total(self):
        data=fresh();data['formula_version']=VERSION_COACH
        data['blue']['roles']['打野']='不存在的英雄'
        for side in ('blue','red'):data[side]['counter_links']=[];data[side]['synergy_links']=[]
        result=compare(data,ROOT)
        self.assertIsNone(result['blue']['hero_profiles']['不存在的英雄']['strength'])
        self.assertIsNone(result['blue']['strength_points'])
        self.assertNotIn('total',result['blue'])
        self.assertTrue(any(p['strength'] is not None for p in result['blue']['hero_profiles'].values()))

    def test_no_cross_position_borrowing(self):
        data=fresh();data['formula_version']=VERSION_COACH
        ratings=load_ratings(ROOT)
        rows={(r['hero'],r['role']) for r in ratings['heroes']}
        heroes=set(data['blue']['roles'].values())|set(data['red']['roles'].values())
        candidate=next((r for r in ratings['heroes'] if r['hero'] not in heroes and (r['hero'],'打野') not in rows),None)
        self.assertIsNotNone(candidate)
        data['blue']['roles']['打野']=candidate['hero']
        for side in ('blue','red'):data[side]['counter_links']=[];data[side]['synergy_links']=[]
        self.assertIsNone(compare(data,ROOT)['blue']['hero_profiles'][candidate['hero']]['strength'])

    def test_low_sample_peak_evidence_remains_separate_from_primary_score(self):
        from report_provenance import build_context
        data=fresh();data['formula_version']=VERSION_COACH
        ratings=load_ratings(ROOT)
        lookup={(r['hero'],r['role']):r for r in ratings['heroes']}
        occupied={h for side in ('blue','red') for h in data[side]['roles'].values()}
        row=next(r for r in ratings['heroes'] if r['picks']<5 and r['hero'] not in occupied)
        side,role,h='blue',row['role'],row['hero']
        data[side]['roles'][role]=h
        for team in ('blue','red'):data[team]['counter_links']=[];data[team]['synergy_links']=[]
        data[side]['hero_profiles']={h:{'role':role,'peak_lookup':'retrieved'}}
        context=build_context(data,ROOT)
        self.assertIn('peak_statistics',context['heroes'][side][h])
        self.assertEqual(context['heroes'][side][h]['score'],lookup.get((h,role),{}).get('score'))
        self.assertEqual(compare(data,ROOT)[side]['hero_profiles'][h]['strength'],lookup.get((h,role),{}).get('score'))

    def test_complete_one_side_does_not_propagate_half_total(self):
        data=fresh();data['formula_version']=VERSION_COACH
        data['blue']['dimensions']=old_matchup()['blue']['dimensions']
        result=compare(data,ROOT)
        self.assertIn('total',result['blue'])
        self.assertNotIn('total',result['red'])
        self.assertEqual(result['score_status'],'annual_statistics_partial')

class AnnualEvidenceBoundaryTests(unittest.TestCase):
    def changed(self,hero,role='中路'):
        data=fresh();data['formula_version']=VERSION_COACH
        data['blue']['roles'][role]=hero
        data.pop('assessment',None)
        for side in ('blue','red'):
            data[side]['counter_links']=[];data[side]['synergy_links']=[];data[side].pop('hero_profiles',None)
        return data

    def test_ban_only_retains_real_totals_but_no_strength(self):
        from report_provenance import build_context
        ratings=load_ratings(ROOT);data=self.changed('貂蝉')
        row=build_context(data,ROOT)['heroes']['blue']['貂蝉']
        self.assertEqual(row['all_picks'],ratings['hero_totals']['貂蝉']['all_picks'])
        self.assertEqual(row['bans'],ratings['hero_totals']['貂蝉']['bans'])
        self.assertEqual(row['picks'],0);self.assertIsNone(row['win_rate']);self.assertIsNone(row['score'])
        scored=compare(data,ROOT)['blue']['hero_profiles']['貂蝉']
        self.assertEqual(scored['annual_statistics'],row);self.assertIsNone(scored['strength'])
        self.assertIn(row['peak_statistics']['status'],('retrieved','no_row'))

    def test_unknown_role_does_not_claim_zero_and_absent_hero_does_not_either(self):
        from report_provenance import annual_context
        ratings=copy.deepcopy(load_ratings(ROOT));data=self.changed('貂蝉')
        ratings['hero_totals']['貂蝉']['unknown_role_picks']=1
        row=annual_context(data,ratings,ROOT)['heroes']['blue']['貂蝉']
        self.assertIsNone(row['picks']);self.assertIsNone(row['score'])
        missing=annual_context(self.changed('不存在的英雄'),ratings,ROOT)['heroes']['blue']['不存在的英雄']
        self.assertIsNone(missing['picks']);self.assertNotIn('all_picks',missing)

    def test_peak_future_block_opt_out_and_explicit_latest(self):
        from report_provenance import annual_context
        ratings=copy.deepcopy(load_ratings(ROOT));data=self.changed('貂蝉')
        data['statistics_snapshot']=ratings['snapshot_id']
        self.assertTrue(annual_context(data,ratings,ROOT)['is_latest_snapshot'])
        ratings['cutoff']='2026-01-01'
        row=annual_context(data,ratings,ROOT)['heroes']['blue']['貂蝉']
        self.assertEqual(row['peak_statistics']['status'],'future_snapshot_not_used')
        self.assertIsNone(row['peak_statistics']['source_url'])
        data['use_peak1000']=False
        self.assertEqual(annual_context(data,ratings,ROOT)['heroes']['blue']['貂蝉']['peak_statistics']['status'],'declined')

    def test_multiclass_family_uses_single_slot_in_team_and_draft(self):
        for cross_team in (False,True):
            data=self.changed('元流之子·法师')
            side='red' if cross_team else 'blue'
            data[side]['roles']['对抗路']='元流之子·坦克'
            with self.subTest(cross_team=cross_team),self.assertRaises(ValueError):compare(data,ROOT)
        data=self.changed('元流之子·法师');data['red']['roles']['对抗路']='元流之子·坦克';data['mode']='ultimate';data['red']['roles']['发育路']='后羿'
        self.assertEqual(compare(data,ROOT)['formula_version'],VERSION_COACH)

    def test_partial_dimensions_center_keeps_radar_and_unknown_totals(self):
        import shutil,subprocess
        if not shutil.which('node'):self.skipTest('Node不可用，浏览器验收覆盖模板')
        template=(ROOT/'assets/templates/annual-report.html').read_text(encoding='utf8')
        code=template.split("<script>\n",1)[1].split('const P=D.presentation',1)[0]
        for missing_side in ('blue','both'):
            data=fresh();data['formula_version']=VERSION_COACH
            for side in ('blue','red'):
                dims=old_matchup()['blue']['dimensions']
                data[side]['dimensions']={k:v for k,v in dims.items() if missing_side not in (side,'both') or k in ('strength','counter','synergy','structure','engage','sidelane')}
            result=compare(data,ROOT)
            payload={'comparison':result,'context':{},'assets':{'heroes':{}},'presentation':{}}
            prelude='const window={}; const document={getElementById:(id)=>id==="report-data"?{textContent:'+json.dumps(json.dumps(payload))+'}:{}};\n'
            run=subprocess.run(['node'],input=prelude+code+'\nconsole.log(center());',text=True,encoding='utf8',capture_output=True)
            self.assertEqual(run.returncode,0,run.stderr)
            self.assertIn('radar-well',run.stdout);self.assertIn('合计待核',run.stdout)
            self.assertNotIn('undefined',run.stdout);self.assertNotIn('NaN',run.stdout)

class SingleHeroCLIConsistencyTests(unittest.TestCase):
    def query(self,*args):
        import subprocess,os
        run=subprocess.run([sys.executable,str(ROOT/'scripts/annual_coach_strength.py'),*args],
                           capture_output=True,text=True,encoding='utf8',
                           env={**os.environ,'PYTHONIOENCODING':'utf-8'})
        self.assertEqual(run.returncode,0,run.stderr)
        return json.loads(run.stdout)

    def test_normal_query_preserves_formula_fields(self):
        result=self.query('--hero','敖隐','--role','发育路')
        expected=next(r for r in load_ratings(ROOT)['heroes'] if r['hero']=='敖隐' and r['role']=='发育路')
        self.assertEqual(len(result['heroes']),1)
        for key,value in expected.items():self.assertEqual(result['heroes'][0][key],value,key)
        self.assertTrue(result['heroes'][0]['score_eligible'])

    def test_ban_only_matches_complete_bp_evidence_and_supports_opt_out(self):
        from report_provenance import build_context
        result=self.query('--hero','貂蝉','--role','中路')
        data=AnnualEvidenceBoundaryTests().changed('貂蝉')
        self.assertEqual(result['heroes'][0],build_context(data,ROOT)['heroes']['blue']['貂蝉'])
        self.assertIsNone(result['score'])
        disabled=self.query('--hero','貂蝉','--role','中路','--no-peak1000')
        self.assertEqual(disabled['heroes'][0]['peak_statistics']['status'],'declined')
        self.assertEqual(result['heroes'][0]['bans'],disabled['heroes'][0]['bans'])

    def test_never_observed_query_does_not_create_zero(self):
        result=self.query('--hero','不存在的英雄','--role','打野')
        row=result['heroes'][0]
        self.assertIsNone(row['picks']);self.assertIsNone(row['score']);self.assertNotIn('all_picks',row)
        self.assertIsNone(result['hero_totals']['不存在的英雄'])

if __name__=='__main__':unittest.main()
