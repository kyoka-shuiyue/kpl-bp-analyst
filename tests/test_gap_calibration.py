"""合成开发数据验证拟合、系列隔离、时序与同源十四项换算；不读取比赛赛果。"""
import copy
import math
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from gap_calibration import (MODEL, fit_gap_profile, gap_probability, validate_gap_profile,
                             resolve_gap_profile, digest, _groups, _derivative, _objective)
from score_bp import CAPS, build_score_prediction, prediction_date
ROOT = Path(__file__).resolve().parents[1]


def samples(count=4):
    return [{'game_id': 'synthetic-game-'+str(i), 'series_id': 'synthetic-series-'+str(i),
             'blue_total': 60, 'red_total': 50, 'blue_won': True} for i in range(count)]


def comparison(blue=75, red=65):
    return {side: {'points': {key: cap*total/100 for key, cap in CAPS.items()}}
            for side, total in [('blue', blue), ('red', red)]}


def profile():
    return fit_gap_profile(samples(), training_cutoff='2026-01-01')


class GapFitTests(unittest.TestCase):
    def test_fit_is_bounded_deterministic_and_series_validated(self):
        rows = samples()
        before = copy.deepcopy(rows)
        p = fit_gap_profile(rows, training_cutoff='2026-01-01')
        self.assertEqual(rows, before)
        self.assertEqual(p, fit_gap_profile(list(reversed(rows)), training_cutoff='2026-01-01'))
        self.assertIs(validate_gap_profile(p), p)
        self.assertTrue(p['enabled'])
        self.assertGreater(p['k'], 0)
        self.assertLessEqual(p['k'], .20)
        self.assertLess(p['fit_objective'], p['baseline_objective'])
        self.assertLess(p['validation']['brier'], p['validation']['baseline_brier'])
        self.assertEqual(p['training_counts'], {'games': 4, 'series': 4})
        self.assertEqual(len(p['validation']['folds']), 4)
        self.assertNotIn('synthetic-game-', str(p))
        self.assertNotIn('synthetic-series-', str(p))
        self.assertNotIn('blue_won', str(p))

    def test_each_series_has_one_weight_regardless_of_repeated_games(self):
        rows = samples()
        repeated = rows + [dict(rows[0], game_id='copy-'+str(i)) for i in range(30)]
        p, q = (fit_gap_profile(x, training_cutoff='2026-01-01') for x in (rows, repeated))
        self.assertAlmostEqual(p['fitted_k'], q['fitted_k'], places=14)
        self.assertAlmostEqual(p['validation']['brier'], q['validation']['brier'], places=14)

    def test_solver_is_stationary_for_exact_penalized_objective(self):
        rows = samples()
        p = fit_gap_profile(rows, training_cutoff='2026-01-01')
        k, groups, eps = p['fitted_k'], _groups(rows), 1e-6
        self.assertAlmostEqual(_derivative(groups, k), 0, places=12)
        numeric = (_objective(groups, k+eps)-_objective(groups, k-eps))/(2*eps)
        self.assertAlmostEqual(numeric, 0, places=7)
        self.assertLess(_objective(groups, k), _objective(groups, k-.001))
        self.assertLess(_objective(groups, k), _objective(groups, k+.001))

    def test_fold_fit_excludes_heldout_series(self):
        rows = samples()
        p = fit_gap_profile(rows, training_cutoff='2026-01-01')
        for i, fold in enumerate(p['validation']['folds']):
            train = rows[:i] + rows[i+1:]
            independent = fit_gap_profile(train, training_cutoff='2026-01-01')
            self.assertEqual(fold['k'], independent['fitted_k'])
            self.assertEqual(fold['training_series'], 3)

    def test_fewer_than_four_series_never_enables_positive_fit(self):
        for count in range(4):
            with self.subTest(count=count):
                p = fit_gap_profile(samples(count), training_cutoff='2026-01-01')
                self.assertFalse(p['enabled'])
                self.assertEqual(p['k'], 0)
                self.assertEqual(p['reason'], 'insufficient_development_series')
                self.assertIsNone(p['validation']['brier'])
                self.assertEqual(p['validation']['folds'], [])
                validate_gap_profile(p)

    def test_positive_full_fit_does_not_override_failed_holdout_gate(self):
        rows = samples(); rows[0]['blue_won'] = False
        p = fit_gap_profile(rows, training_cutoff='2026-01-01')
        self.assertGreater(p['fitted_k'], 0)
        self.assertFalse(p['enabled'])
        self.assertEqual(p['k'], 0)
        self.assertEqual(p['reason'], 'series_holdout_brier_not_improved')
        validate_gap_profile(p)

    def test_negative_direction_evidence_cannot_reverse_score_direction(self):
        rows = [dict(row, blue_won=False) for row in samples()]
        p = fit_gap_profile(rows, training_cutoff='2026-01-01')
        self.assertEqual(p['fitted_k'], 0)
        self.assertEqual(p['reason'], 'nonpositive_fitted_slope')

    def test_swapping_teams_preserves_fit_and_complements_predictions(self):
        rows = samples()
        swapped = [dict(row, blue_total=row['red_total'], red_total=row['blue_total'], blue_won=not row['blue_won']) for row in rows]
        p, q = (fit_gap_profile(x, training_cutoff='2026-01-01') for x in (rows, swapped))
        self.assertAlmostEqual(p['fitted_k'], q['fitted_k'], places=14)
        self.assertAlmostEqual(p['validation']['brier'], q['validation']['brier'], places=14)
        for a, b in [(75,65), (0,0), (100,0), (0,80), (50,50), (99,1), (1,99)]:
            self.assertAlmostEqual(gap_probability(a,b,p['k'])+gap_probability(b,a,p['k']), 1)

    def test_training_rejects_non_development_duplicate_missing_and_bad_values(self):
        bad = []
        row = samples()[0]
        bad.extend([[row, row], [dict(row, split='heldout')], [dict(row, series_id='')],
                    [dict(row, extra='x')], [dict(row, blue_won='true')],
                    [{k:v for k,v in row.items() if k != 'blue_won'}]])
        for value in [True, float('nan'), float('inf'), -1, 101, '60']:
            bad.append([dict(row, blue_total=value)])
        for rows in bad:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                fit_gap_profile(rows, training_cutoff='2026-01-01')
        with self.assertRaises(ValueError):
            fit_gap_profile(samples(), training_cutoff='2026-01-01', dataset_role='heldout')
        for value in ['2026-1-1', '2026-02-30', None]:
            with self.assertRaises(ValueError):
                fit_gap_profile(samples(), training_cutoff=value)

    def test_profile_tampering_or_inconsistent_metadata_is_rejected(self):
        for mutate in [lambda p: p.update(k=-.01), lambda p: p.update(k=.21),
                       lambda p: p.update(input_sha256='bad'), lambda p: p.update(extra='x'),
                       lambda p: p['training_counts'].update(series=5),
                       lambda p: p['validation'].update(brier=0),
                       lambda p: p.update(enabled=False),
                       lambda p: p['validation']['folds'][0].update(fold=2),
                       lambda p: p.update(training_cutoff='2026-1-1')]:
            p = profile(); mutate(p)
            p['profile_sha256'] = digest({k:v for k,v in p.items() if k != 'profile_sha256'})
            with self.assertRaises(ValueError):
                validate_gap_profile(p)
        p = profile(); p['training_cutoff'] = '2025-01-01'
        with self.assertRaisesRegex(ValueError, '哈希'):
            validate_gap_profile(p)


class GapPredictionTests(unittest.TestCase):
    def test_legacy_default_remains_original_integer_ratio(self):
        prediction = build_score_prediction(comparison())
        self.assertEqual(prediction['method'], 'indicator70-judgment30-v1')
        self.assertEqual(prediction['blue_percent'], 54)
        self.assertAlmostEqual(prediction['blue_percent_unrounded'], 100*75/140)
        self.assertNotIn('calibration', prediction)

    def test_conversion_uses_same_fourteen_points_without_reweighting(self):
        old = build_score_prediction(comparison())
        new = build_score_prediction(comparison(), model=MODEL, profile=profile(), as_of='2026-01-02')
        for side in ('blue','red'):
            self.assertEqual(new[side], old[side])
        self.assertEqual(new['score_difference_blue_minus_red'], 10)
        self.assertEqual(new['baseline_blue_percent_unrounded'], old['blue_percent_unrounded'])
        self.assertGreater(new['blue_percent_unrounded'], old['blue_percent_unrounded'])
        self.assertEqual(new['conversion_label'], '开发样本换算')
        self.assertFalse(new['calibrated'])
        self.assertIn('未证实长期准确性', new['limits'])

    def test_no_profile_unknown_date_future_and_insufficient_evidence_are_explicit(self):
        cases = [(None, '2026-01-02', 'no_profile'), (profile(), None, 'unknown_prediction_date'),
                 (profile(), '2026-01-01', 'profile_not_strictly_before_prediction'),
                 (profile(), '2025-12-31', 'profile_not_strictly_before_prediction'),
                 (fit_gap_profile(samples(3), training_cutoff='2026-01-01'), '2026-01-02', 'insufficient_development_series')]
        for p, date, reason in cases:
            with self.subTest(reason=reason):
                new = build_score_prediction(comparison(), model=MODEL, profile=p, as_of=date)
                self.assertEqual(new['calibration']['reason'], reason)
                self.assertEqual(new['calibration']['k'], 0)
                self.assertEqual(new['blue_percent_unrounded'], 100*75/140)
                self.assertEqual(new['conversion_label'], '原比例')
                self.assertIn(new['calibration']['reason_text'], new['limits'])

    def test_zero_edges_missing_and_complementary_two_decimal_display(self):
        for b,r in [(0,0),(100,0),(0,100),(75,65),(54.375,45.625),(50.001,50)]:
            with self.subTest(blue=b,red=r):
                a = build_score_prediction(comparison(b,r), model=MODEL, profile=profile(), as_of='2026-01-02')
                z = build_score_prediction(comparison(r,b), model=MODEL, profile=profile(), as_of='2026-01-02')
                self.assertAlmostEqual(a['blue_percent_unrounded']+z['blue_percent_unrounded'],100)
                self.assertAlmostEqual(a['blue_percent']+a['red_percent'],100)
                self.assertAlmostEqual(a['blue_percent']+z['blue_percent'],100)
                self.assertAlmostEqual(a['blue_percent']*100,round(a['blue_percent']*100))
        data=comparison();data['blue']['points']['opening']=None
        pending=build_score_prediction(data,model=MODEL,profile=profile(),as_of='2026-01-02')
        self.assertEqual(pending['status'],'pending')
        self.assertIsNone(pending['blue_percent'])
        self.assertIsNone(pending['blue']['total'])

    def test_unknown_models_and_implicit_profile_are_rejected(self):
        for kwargs in [{'model':'other'}, {'profile':profile()}, {'as_of':'2026-01-02'},
                       {'model':MODEL,'as_of':'yesterday'}]:
            with self.assertRaises(ValueError):
                build_score_prediction(comparison(),**kwargs)

    def test_actual_date_is_used_and_cannot_be_overridden(self):
        self.assertEqual(prediction_date({}, {'before_game_date':'2026-01-02'}),'2026-01-02')
        for data in [{'date':'2026-01-02'}, {'presentation':{'match_date':'2026-01-02'}},
                     {'presentation':{'date':'2026-01-02'}}, {'prediction_as_of':'2026-01-02'},
                     {'before_date':'2026-01-02'}]:
            self.assertEqual(prediction_date(data,{}),'2026-01-02')
        self.assertIsNone(prediction_date({},{}))
        with self.assertRaisesRegex(ValueError,'改写'):
            prediction_date({'prediction_as_of':'2026-11-01'}, {'before_game_date':'2026-01-02'})
        with self.assertRaisesRegex(ValueError,'冲突'):
            prediction_date({'date':'2026-01-03'}, {'before_game_date':'2026-01-02'})


@unittest.skipUnless(shutil.which('node'), '需要Node检查报告展示函数')
class GapTemplateTests(unittest.TestCase):
    def test_whole_template_script_syntax(self):
        text = (ROOT/'assets/templates/annual-report.html').read_text(encoding='utf8')
        script = text.split('<script>')[1].split('</script>')[0]
        result = subprocess.run(['node','--check'],input=script,text=True,capture_output=True,encoding='utf8')
        self.assertEqual(result.returncode,0,result.stderr)

    def test_banner_equation_fourteen_deltas_and_fallback_share_same_prediction(self):
        text = (ROOT/'assets/templates/annual-report.html').read_text(encoding='utf8')
        functions = text[text.index('function displayPercent('):text.index('function draftProcess(')]
        for p, as_of, label in [(profile(),'2026-01-02','开发样本换算'),
                                (profile(),'2026-01-01','原比例'), (None,None,'原比例')]:
            c = comparison()
            pk = build_score_prediction(c,model=MODEL,profile=p,as_of=as_of)
            setup = ('const PK='+json.dumps(pk,ensure_ascii=False)+';const C='+json.dumps(c)+';'+
                     'const caps='+json.dumps(CAPS)+';const names=Object.fromEntries(Object.keys(caps).map(k=>[k,k]));'+
                     'const TC=null,P={},D={assets:{logo:{uri:""}}},sideName={blue:"蓝队",red:"红队"},sideWord={blue:"蓝方",red:"红方"};'+
                     'const esc=v=>String(v??""),fmt=(v,d=1)=>typeof v==="number"?v.toFixed(d):"—";')
            result = subprocess.run(['node','-e',setup+functions+
                'process.stdout.write(JSON.stringify({banner:predictionBanner(),evidence:predictionEvidence()}));'],
                text=True,capture_output=True,encoding='utf8')
            self.assertEqual(result.returncode,0,result.stderr)
            shown=json.loads(result.stdout)
            self.assertIn(f"{pk['blue_percent']:.2f}",shown['banner'])
            self.assertIn(f"{pk['red_percent']:.2f}",shown['banner'])
            self.assertIn(label,shown['banner'])
            self.assertIn('logistic(log(T蓝/T红)+k×(T蓝−T红))',shown['evidence'])
            self.assertIn(pk['calibration']['reason_text'],shown['evidence'])
            self.assertEqual(shown['evidence'].count('data-point-key='),14)
            self.assertIn(f"{pk['blue_percent']:.2f}%",shown['evidence'])
            self.assertIn('未证实长期准确',shown['banner'])


class GapRenderTests(unittest.TestCase):
    def test_render_does_not_accept_conflicting_manual_heading_or_basis(self):
        from test_score_prediction import annual_fixture
        from score_bp import compare
        from render_report import render
        data = annual_fixture()
        data['presentation']={'header_verdict':'绝对获胜','header_basis':'孤立的旧版依据',
                              'blue_label':'蓝队','red_label':'红队'}
        c = compare(data,ROOT)
        c['score_prediction'] = build_score_prediction(c,model=MODEL,profile=profile(),as_of='2026-01-02')
        with tempfile.TemporaryDirectory() as directory, patch('render_report.compare',return_value=c):
            path=Path(directory)/'report.html'
            render(data,path,ROOT)
            payload=json.loads(path.read_text(encoding='utf8').split('<script id="report-data" type="application/json">')[1].split('</script>')[0])
        self.assertEqual(payload['comparison']['score_prediction'],c['score_prediction'])
        self.assertNotIn('绝对获胜',payload['presentation']['header_verdict'])
        self.assertNotIn('孤立的旧版依据',payload['presentation']['header_basis'])
        self.assertIn('开发样本换算',payload['presentation']['header_basis'])
        self.assertIn(f"{c['blue']['total']:.2f} / {c['red']['total']:.2f}",payload['presentation']['header_basis'])


if __name__=='__main__':
    unittest.main()
