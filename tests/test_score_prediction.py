"""70/30同源预测：验证权重、完整性、换边、数据隔离和渲染入口。"""
import copy
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from score_bp import CAPS, RADAR, SUPPLEMENT, SIMULATION, build_score_prediction, compare, test_matchup
from test_snapshot_selection import fresh
from render_report import render


def fixture(blue=(70,30), red=(70,30)):
    result = {}
    for side, (indicator,judgment) in [('blue',blue),('red',red)]:
        points={k:cap*(judgment/30 if k in SIMULATION else indicator/70) for k,cap in CAPS.items()}
        result[side]={'points':points}
    return result


def annual_fixture():
    data=fresh()
    for side in ('blue','red'):
        data[side]['dimensions']=copy.deepcopy(test_matchup()[side]['dimensions'])
    return data


class ScorePredictionTests(unittest.TestCase):
    def test_player_and_team_labels_do_not_change_lineup_odds(self):
        data = annual_fixture()
        original = compare(data)
        data['presentation'] = {'blue_label': '甲队', 'red_label': '乙队'}
        data['players'] = {
            side: {hero: f'{side}-{i}' for i, hero in enumerate(data[side]['roles'].values())}
            for side in ('blue', 'red')
        }
        renamed = compare(data)
        self.assertEqual(original['score_prediction']['status'], 'estimated')
        self.assertEqual(renamed['score_prediction'], original['score_prediction'])
        for side in ('blue', 'red'):
            self.assertEqual(renamed[side]['points'], original[side]['points'])

    def test_weights_are_applied_once_and_match_full_total(self):
        result=build_score_prediction(fixture((70,0),(0,30)))
        self.assertEqual((result['blue_percent'],result['red_percent']),(70,30))
        self.assertEqual(result['weights'],dict(indicators=.7,judgment=.3))
        self.assertFalse(result['calibrated'])
        result=build_score_prediction(fixture((49,24),(56,18)))
        self.assertAlmostEqual(result['blue']['total'],73)
        self.assertAlmostEqual(result['red']['total'],74)
        self.assertAlmostEqual(result['blue_percent_unrounded'],100*73/147)
        self.assertEqual(result['favored_side'],'red')

    def test_original_75_to_65_example(self):
        result=build_score_prediction(fixture((55,20),(45,20)))
        self.assertEqual((result['blue_percent'],result['red_percent']),(54,46))
        self.assertAlmostEqual(result['blue_percent_unrounded'],100*75/140)

    def test_swap_symmetry_and_zero_edges(self):
        for values in [((0,0),(0,0)),((70,30),(0,0)),((35,15),(35,15)),
                       ((54.25,21.5),(51.5,18.75)),((49,24),(56,18))]:
            with self.subTest(values=values):
                a=build_score_prediction(fixture(*values))
                b=build_score_prediction(fixture(*reversed(values)))
                self.assertEqual(a['blue_percent']+b['blue_percent'],100)
                self.assertAlmostEqual(a['blue_percent_unrounded']+b['blue_percent_unrounded'],100)
                self.assertEqual(a['blue_percent']+a['red_percent'],100)
        self.assertEqual(build_score_prediction(fixture((0,0),(0,0)))['blue_percent'],50)

    def test_missing_never_becomes_zero_or_historical_fallback(self):
        data=fixture()
        data['blue']['points']['opening']=None
        result=build_score_prediction(data)
        self.assertEqual(result['status'],'pending')
        self.assertEqual(result['blue']['missing_dimensions'],['opening'])
        self.assertEqual(result['blue']['indicator_points'],70)
        self.assertIsNone(result['blue']['judgment_points'])
        self.assertIsNone(result['blue_percent'])
        self.assertIsNone(result['red_percent'])
        self.assertEqual(result['red']['total'],100)

    def test_bad_points_and_divergent_totals_are_rejected(self):
        for value in [float('nan'),float('inf'),-1,True,16]:
            data=fixture();data['blue']['points']['strength']=value
            with self.subTest(value=value),self.assertRaises(ValueError):build_score_prediction(data)
        data=fixture();data['blue']['total']=75
        with self.assertRaisesRegex(ValueError,'同一分项'):build_score_prediction(data)
        data=fixture();data['blue']['objective_total']=50
        with self.assertRaisesRegex(ValueError,'同一分项'):build_score_prediction(data)

    def test_indicator_and_judgment_change_probability_monotonically(self):
        data=annual_fixture();before=copy.deepcopy(data)
        original=compare(data,ROOT)
        self.assertEqual(data,before)
        for key in ('objectives','first_fight'):
            changed=copy.deepcopy(data)
            changed['blue']['dimensions'][key]['parts']={part:9 for part in changed['blue']['dimensions'][key]['parts']}
            result=compare(changed,ROOT)
            self.assertGreater(result['score_prediction']['blue_percent_unrounded'],original['score_prediction']['blue_percent_unrounded'])
            for side in ('blue','red'):
                self.assertEqual(result[side]['hero_profiles'],original[side]['hero_profiles'])
                self.assertEqual(result[side]['strength_points'],original[side]['strength_points'])

    def test_annual_prediction_is_same_as_all_fourteen_point_contributions(self):
        result=compare(annual_fixture(),ROOT)
        prediction=result['score_prediction']
        for side in ('blue','red'):
            team=result[side];row=prediction[side]
            self.assertAlmostEqual(row['indicator_points'],team['radar_total']+team['supplement_total'])
            self.assertAlmostEqual(row['judgment_points'],team['simulation_total'])
            self.assertAlmostEqual(row['total'],sum(team['points'].values()))
            self.assertAlmostEqual(row['total'],team['total'])

    def test_render_uses_computed_direction_and_never_calls_historical_estimator(self):
        data=annual_fixture()
        for side,value in [('blue',9),('red',3)]:
            for dim in data[side]['dimensions'].values():
                dim['parts']={part:value for part in dim['parts']}
        data['presentation']={'blue_label':'蓝方样本','red_label':'红方样本','header_verdict':'红方一定获胜'}
        data['score_prediction']={'blue_percent':0,'red_percent':100}  # 输入不能覆盖派生结果
        with tempfile.TemporaryDirectory() as directory,patch('matchup_win_rate.estimate_matchup',side_effect=AssertionError('默认不得调用')):
            path=Path(directory)/'report.html'
            render(data,path,ROOT)
            text=path.read_text(encoding='utf8')
            payload=json.loads(text.split('<script id="report-data" type="application/json">')[1].split('</script>')[0])
        p=payload['comparison']['score_prediction']
        self.assertGreater(p['blue_percent'],50)
        self.assertIn('蓝方样本',payload['presentation']['header_verdict'])
        self.assertNotIn('红方一定获胜',payload['assessment']['verdict'])
        self.assertNotIn('matchup_win_rate',payload)

    def test_partial_render_has_pending_overall_headline(self):
        data=annual_fixture();del data['red']['dimensions']['first_fight']
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'report.html'
            render(data,path,ROOT)
            payload=json.loads(path.read_text(encoding='utf8').split('<script id="report-data" type="application/json">')[1].split('</script>')[0])
        self.assertEqual(payload['comparison']['score_prediction']['status'],'pending')
        self.assertEqual(payload['presentation']['header_verdict'],'综合胜率待评')

    def test_reviewed_report_uses_overall_points_when_counter_favors_other_side(self):
        from test_team_counter import sample_v2
        data = sample_v2()
        data['presentation'] = {'blue_label':'蓝队', 'red_label':'红队'}
        data['team_counter']['basis'] = '只说明红队在这一条交互上占优'
        data['assessment']['dimension_readout'] = {'engage': {'verdict':'可到达目标才产生接触'}}
        for side, value, counter in [('blue', 8.2, 4.5), ('red', 4.3, 7.5)]:
            dims = data[side]['dimensions']
            for key, original in test_matchup()[side]['dimensions'].items():
                if key in ('strength', 'counter'):
                    continue
                dim = dims[key] = copy.deepcopy(original)
                dim['parts'] = {part: value for part in dim['parts']}
                for ev in dim['evidence']:
                    ev.update(effect_refs=[side+'-effect'], scenario_refs=['S1'])
            for row in data['team_counter'][side].values():
                row['score'] = counter
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'reviewed.html'
            render(data, path, ROOT)
            page = path.read_text(encoding='utf8')
        d = json.loads(page.split('<script id="report-data" type="application/json">')[1].split('</script>')[0])
        prediction = d['comparison']['score_prediction']
        self.assertEqual((prediction['favored_side'], d['team_counter']['direction']), ('blue','red'))
        self.assertIn('蓝队', d['presentation']['header_verdict'])
        self.assertNotIn(data['team_counter']['basis'], d['presentation']['header_basis'])
        self.assertIn(f"{prediction['blue']['total']:.2f} / {prediction['red']['total']:.2f}", d['presentation']['header_basis'])
        self.assertIn('主观推演', d['presentation']['header_basis'])
        self.assertIn('哪些分项拉开了总分', page)
        self.assertIn('可到达目标才产生接触', str(d['assessment']['dimension_readout']))


if __name__=='__main__':
    unittest.main()
