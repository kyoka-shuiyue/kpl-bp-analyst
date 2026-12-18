"""赛前时点的真实源过滤、入口一致性与防穿越回归。"""
import copy
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from annual_coach_strength import load_ratings,rate_document,VERSION_COACH
from report_provenance import build_context,annual_hero_context
from score_bp import compare
from render_report import render


def matchup():
    data=json.loads((ROOT/'references/data/example-matchup-v6-20261031.json').read_text(encoding='utf8'))
    data['formula_version']=VERSION_COACH
    data.pop('statistics_snapshot',None)
    for side in ('blue','red'):
        data[side].pop('hero_profiles',None)
    return data


class PrematchTests(unittest.TestCase):
    def test_november_eighth_excludes_entire_day_and_recomputes_all_fields(self):
        data_dir=ROOT/'references/data'
        manifest=json.loads((data_dir/'manifest.json').read_text(encoding='utf8'))
        raw=json.loads((data_dir/manifest['latest_snapshot']['draft_bp']).read_text(encoding='utf8'))
        games=[g for g in raw['games'] if g['date']<'2026-11-08']
        expected_totals,expected_rows=rate_document({**raw,'games':games})
        result=load_ratings(ROOT,before_date='2026-11-08')
        self.assertEqual((result['games'],result['ultimate_games'],result['series'],result['cutoff']),(226,4,52,'2026-11-07'))
        self.assertEqual(result['hero_totals'],expected_totals)
        self.assertEqual(result['heroes'],expected_rows)
        future_urls={g['source_url'] for g in raw['games'] if g['date']>='2026-11-08'}
        self.assertFalse(future_urls & {s['url'] for s in result['sources']})
        self.assertFalse(future_urls & {r['source_url'] for r in result['heroes']})

    def test_november_fourteenth_retains_232_without_changing_default_formula(self):
        default=load_ratings(ROOT)
        selected=load_ratings(ROOT,before_date='2026-11-14')
        self.assertEqual((selected['games'],selected['ultimate_games']),(232,5))
        self.assertEqual(selected['heroes'],default['heroes'])
        self.assertEqual(selected['hero_totals'],default['hero_totals'])
        self.assertNotIn('before_date',default)
        self.assertEqual(selected['source_snapshot_id'],default['snapshot_id'])
        self.assertEqual(selected['source_cutoff'],'2026-11-08')
        self.assertEqual(selected['effective_scope'],'strictly_before_date')

    def test_no_history_and_invalid_dates_never_fall_back(self):
        for value in ('2026-01-01','2026-09-28','2026-11-31','20261108','2026-1-1','',12):
            with self.subTest(value=value),self.assertRaises(ValueError):load_ratings(ROOT,before_date=value)
        for entry in (compare,build_context):
            with self.assertRaises(ValueError):entry({**matchup(),'before_date':None},ROOT)

    def test_explicit_snapshot_remains_source_ceiling(self):
        historical='2026-10-30-source-through-2026-10-29'
        result=load_ratings(ROOT,historical,before_date='2026-11-08')
        self.assertEqual((result['games'],result['ultimate_games'],result['cutoff']),(177,2,'2026-10-29'))
        self.assertEqual(result['source_snapshot_id'],historical)
        early=load_ratings(ROOT,historical,before_date='2026-10-29')
        self.assertEqual((early['games'],early['ultimate_games'],early['cutoff']),(171,1,'2026-10-28'))
        with self.assertRaises(ValueError):load_ratings(ROOT,'missing-snapshot',before_date='2026-11-08')

    def test_old_manual_formulas_reject_timepoint_in_all_entry_points(self):
        for version in ('kpl-bp-v4-20261030','kpl-bp-v5-20261031','kpl-bp-pure-v1-20261106','kpl-bp-v6-20261031'):
            data={**matchup(),'formula_version':version,'statistics_snapshot':'2026-10-30-source-through-2026-10-29','before_date':'2026-11-08'}
            for entry in (compare,build_context):
                with self.subTest(version=version,entry=entry.__name__),self.assertRaisesRegex(ValueError,'旧人工公式'):
                    entry(data,ROOT)

    def test_context_comparison_and_render_have_identical_effective_scope(self):
        data={**matchup(),'before_date':'2026-11-08'}
        context=build_context(data,ROOT);scored=compare(data,ROOT)
        ratings=load_ratings(ROOT,before_date=data['before_date'])
        for key in ('before_date','source_snapshot_id','source_cutoff','effective_scope','scope_id'):
            self.assertEqual(context[key],ratings[key]);self.assertEqual(scored[key],ratings[key])
        for side in ('blue','red'):
            for hero,profile in scored[side]['hero_profiles'].items():
                self.assertEqual(profile['annual_statistics'],context['heroes'][side][hero])
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'prematch.html';render(data,path,ROOT)
            payload=json.loads(re.search(r'<script id="report-data" type="application/json">(.*?)</script>',path.read_text(encoding='utf8'),re.S).group(1))
            self.assertEqual(payload['context'],context);self.assertEqual(payload['comparison'],scored)
            self.assertEqual(payload['mode'],'draft')

    def test_peak_snapshot_at_or_after_target_cannot_enter_evidence(self):
        ratings=load_ratings(ROOT,before_date='2026-10-29')
        manifest=json.loads((ROOT/'references/data/manifest.json').read_text(encoding='utf8'))
        row=annual_hero_context(ratings,'貂蝉','中路',ROOT,manifest=manifest)
        self.assertEqual(row['peak_statistics']['status'],'future_snapshot_not_used')
        self.assertIsNone(row['peak_statistics']['source_url'])
        self.assertIsNone(row['peak_statistics']['win_rate'])
        eligible=load_ratings(ROOT,before_date='2026-11-08')
        prior=annual_hero_context(eligible,'貂蝉','中路',ROOT,manifest=manifest)
        self.assertIn(prior['peak_statistics']['status'],('retrieved','no_row'))
        self.assertLess(prior['peak_statistics']['data_date'],eligible['before_date'])

    def test_scoreboard_and_team_labels_do_not_change_prematch_strength(self):
        data={**matchup(),'before_date':'2026-11-08'}
        baseline=compare(data,ROOT)
        changed=copy.deepcopy(data)
        changed['scoreboard']={'blue':999,'red':0}
        changed['presentation']={'blue_label':'任意甲队','red_label':'任意乙队'}
        for side in ('blue','red'):
            changed[side]['team']='任意队名'
            changed[side]['match_score']=999
        result=compare(changed,ROOT)
        for side in ('blue','red'):
            self.assertEqual(result[side]['hero_profiles'],baseline[side]['hero_profiles'])
            self.assertEqual(result[side]['strength_points'],baseline[side]['strength_points'])

    def test_single_hero_and_render_cli_accept_same_before_date(self):
        env={**os.environ,'PYTHONIOENCODING':'utf-8'}
        command=[sys.executable,str(ROOT/'scripts/annual_coach_strength.py'),'--hero','宫本武藏','--role','打野','--before-date','2026-11-08']
        run=subprocess.run(command,capture_output=True,text=True,encoding='utf8',env=env)
        self.assertEqual(run.returncode,0,run.stderr)
        single=json.loads(run.stdout)
        data={**matchup(),'before_date':'2026-11-08'}
        expected=build_context(data,ROOT)
        self.assertEqual(single['heroes'][0],expected['heroes']['red']['宫本武藏'])
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)/'input.json';out=Path(temp)/'output.html'
            source.write_text(json.dumps(matchup(),ensure_ascii=False),encoding='utf8')
            cli=subprocess.run([sys.executable,str(ROOT/'scripts/render_report.py'),'--offline',str(source),'--output',str(out),'--before-date','2026-11-08'],capture_output=True,text=True,encoding='utf8',env=env)
            self.assertEqual(cli.returncode,0,cli.stderr)
            payload=json.loads(re.search(r'<script id="report-data" type="application/json">(.*?)</script>',out.read_text(encoding='utf8'),re.S).group(1))
            self.assertEqual(payload['context'],expected)

class BeforeGameTests(unittest.TestCase):
    def test_g1_g6_g7_have_strict_counts_and_target_metadata(self):
        for number,normal in ((1,226),(6,231),(7,232)):
            target=f'2026110801-G{number}'
            result=load_ratings(ROOT,before_game=target)
            with self.subTest(number=number):
                self.assertEqual((result['games'],result['ultimate_games']),(normal,4))
                self.assertEqual(result['before_game'],target)
                self.assertEqual(result['before_game_date'],'2026-11-08')
                self.assertEqual(result['before_game_number'],number)
                self.assertEqual(result['before_game_series_id'],'2026110801')
                self.assertEqual(result['effective_scope'],'strictly_before_game_same_series')
                self.assertNotIn('before_date',result)
                self.assertNotIn(target,{r['source_game_id'] for r in result['heroes']})

    def test_exact_official_match_and_battle_aliases_resolve_without_guessing(self):
        canonical=load_ratings(ROOT,before_game='KPL2026S3M1W1D1-G2')
        for alias in ('2026100201-G2','1054884368_37_1790922838'):
            self.assertEqual(load_ratings(ROOT,before_game=alias),canonical)
        self.assertEqual(load_ratings(ROOT,before_game='48251408_120_1794143879'),
                         load_ratings(ROOT,before_game='2026110801-G7'))
        for invalid in ('2026110801-G8','2026110801','missing-game',1,''):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):load_ratings(ROOT,before_game=invalid)

    def test_same_day_other_series_excluded_and_no_history_is_error(self):
        result=load_ratings(ROOT,before_game='2026100201-G2')
        self.assertEqual((result['games'],result['ultimate_games'],result['series']),(1,0,1))
        self.assertTrue(all(r['source_game_id']=='KPL2026S3M1W1D1-G1' for r in result['heroes']))
        with self.assertRaisesRegex(ValueError,'没有历史普通局'):
            load_ratings(ROOT,before_game='2026100201-G1')
        with self.assertRaisesRegex(ValueError,'所选源快照'):
            load_ratings(ROOT,'2026-10-30-source-through-2026-10-29',before_game='2026110801-G7')

    def test_same_series_history_recomputes_every_row_across_side_switches(self):
        manifest=json.loads((ROOT/'references/data/manifest.json').read_text(encoding='utf8'))
        raw=json.loads((ROOT/'references/data'/manifest['latest_snapshot']['draft_bp']).read_text(encoding='utf8'))
        same_series=[g for g in raw['games'] if g['series_id']=='2026110801']
        self.assertGreater(len({g['blue']['team'] for g in same_series}),1)
        selected=[g for g in raw['games'] if g['date']<'2026-11-08' or
                  g['date']=='2026-11-08' and g['series_id']=='2026110801' and g['game_number']<6]
        expected_totals,expected_rows=rate_document({**raw,'games':selected})
        result=load_ratings(ROOT,before_game='2026110801-G6')
        self.assertEqual(result['hero_totals'],expected_totals)
        self.assertEqual(result['heroes'],expected_rows)
        allowed={g['game_id'] for g in selected}
        self.assertTrue(all(r['source_game_id'] in allowed for r in result['heroes']))

    def test_before_game_excludes_same_day_timeless_peak_snapshot(self):
        ratings=load_ratings(ROOT,before_game='2026110801-G6')
        manifest=json.loads((ROOT/'references/data/manifest.json').read_text(encoding='utf8'))
        manifest['peak1000_snapshot']['data_date']='2026-11-08'
        row=annual_hero_context(ratings,'貂蝉','中路',ROOT,manifest=manifest)
        self.assertEqual(row['peak_statistics']['status'],'future_snapshot_not_used')
        self.assertIsNone(row['peak_statistics']['source_url'])
        self.assertIsNone(row['peak_statistics']['win_rate'])

    def test_mutual_exclusion_and_old_formulas_rejected_everywhere(self):
        with self.assertRaisesRegex(ValueError,'互斥'):
            load_ratings(ROOT,before_date='2026-11-08',before_game='2026110801-G7')
        for entry in (compare,build_context):
            for value in (None,'missing-game'):
                with self.subTest(entry=entry.__name__,value=value),self.assertRaises(ValueError):
                    entry({**matchup(),'before_game':value},ROOT)
            with self.assertRaisesRegex(ValueError,'互斥'):
                entry({**matchup(),'before_date':'2026-11-08','before_game':'2026110801-G7'},ROOT)
            for version in ('kpl-bp-v4-20261030','kpl-bp-v5-20261031','kpl-bp-pure-v1-20261106','kpl-bp-v6-20261031'):
                data={**matchup(),'formula_version':version,'statistics_snapshot':'2026-10-30-source-through-2026-10-29','before_game':'2026110801-G7'}
                with self.subTest(version=version),self.assertRaisesRegex(ValueError,'旧人工公式'):entry(data,ROOT)

    def test_single_cli_compare_context_render_share_game_boundary(self):
        env={**os.environ,'PYTHONIOENCODING':'utf-8'}
        run=subprocess.run([sys.executable,str(ROOT/'scripts/annual_coach_strength.py'),'--hero','宫本武藏','--role','打野','--before-game','48251408_120_1794143879'],capture_output=True,text=True,encoding='utf8',env=env)
        self.assertEqual(run.returncode,0,run.stderr)
        single=json.loads(run.stdout)
        data={**matchup(),'before_game':'2026110801-G7'}
        context=build_context(data,ROOT);result=compare(data,ROOT)
        self.assertEqual(single['heroes'][0],context['heroes']['red']['宫本武藏'])
        for key in ('before_game','before_game_date','before_game_number','before_game_series_id','scope_id'):
            self.assertEqual(single[key],context[key]);self.assertEqual(single[key],result[key])
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)/'input.json';out=Path(temp)/'output.html'
            source.write_text(json.dumps(matchup(),ensure_ascii=False),encoding='utf8')
            cli=subprocess.run([sys.executable,str(ROOT/'scripts/render_report.py'),'--offline',str(source),'--output',str(out),'--before-game','2026110801-G7'],capture_output=True,text=True,encoding='utf8',env=env)
            self.assertEqual(cli.returncode,0,cli.stderr)
            payload=json.loads(re.search(r'<script id="report-data" type="application/json">(.*?)</script>',out.read_text(encoding='utf8'),re.S).group(1))
            self.assertEqual(payload['context'],context);self.assertEqual(payload['comparison'],result)

if __name__=='__main__':unittest.main()
