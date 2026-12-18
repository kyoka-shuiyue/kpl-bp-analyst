"""运营五项实际计分、旧输入兼容与预测/展示一致性。"""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from score_bp import compare, OPERATIONS_PARTS, OPERATIONS_MODEL, LEGACY_SIDELANE_MODEL
from render_report import render
from test_score_prediction import annual_fixture


def operations_fixture():
    data = annual_fixture()
    for side in ('blue', 'red'):
        data[side]['dimensions']['sidelane'] = dict(model=OPERATIONS_MODEL,
            parts={key: 7 for key in OPERATIONS_PARTS},
            evidence=[dict(id=f'{side}-operations-{key}', part=key, status='inference',
                           claim='按同等发育评价五人调度条件，并计入对手回应及重新落位的成本。')
                      for key in OPERATIONS_PARTS])
    return data


class OperationsTests(unittest.TestCase):
    def test_each_component_changes_only_its_axis_and_downstream_totals(self):
        data = operations_fixture()
        original = compare(data, ROOT)
        self.assertAlmostEqual(sum(OPERATIONS_PARTS.values()), 1)
        for key, weight in OPERATIONS_PARTS.items():
            with self.subTest(key=key):
                changed = copy.deepcopy(data)
                changed['blue']['dimensions']['sidelane']['parts'][key] += 2
                before = copy.deepcopy(changed)
                result = compare(changed, ROOT)
                self.assertEqual(changed, before)
                self.assertAlmostEqual(result['blue']['scores_0_10']['sidelane'], 7 + 2 * weight)
                delta = 2 * weight * .4
                self.assertAlmostEqual(result['blue']['total'] - original['blue']['total'], delta)
                self.assertAlmostEqual(result['blue']['objective_total'] - original['blue']['objective_total'], delta)
                self.assertEqual(result['blue']['simulation_total'], original['blue']['simulation_total'])
                self.assertEqual(result['red'], original['red'])
                for side in ('blue', 'red'):
                    self.assertEqual(result[side]['hero_profiles'], original[side]['hero_profiles'])
                for axis in original['blue']['points']:
                    if axis != 'sidelane':
                        self.assertEqual(result['blue']['points'][axis], original['blue']['points'][axis])
                prediction = result['score_prediction']
                self.assertAlmostEqual(prediction['blue_percent_unrounded'],
                                       100 * result['blue']['total'] / (result['blue']['total'] + result['red']['total']))
                self.assertGreater(prediction['blue_percent_unrounded'], original['score_prediction']['blue_percent_unrounded'])

    def test_invalid_and_incomplete_new_model_rejected(self):
        for value in (float('nan'), float('inf'), -1, 10.1, True):
            data = operations_fixture()
            data['blue']['dimensions']['sidelane']['parts']['vision_control'] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, '有效的0–10'):
                compare(data, ROOT)
        for change in ('missing_part', 'unknown_model', 'missing_model', 'missing_reason', 'duplicate_reason'):
            data = operations_fixture()
            dim = data['blue']['dimensions']['sidelane']
            if change == 'missing_part':
                del dim['parts']['vision_control']
            elif change == 'unknown_model':
                dim['model'] = 'unknown-v1'
            elif change == 'missing_model':
                del dim['model']
            elif change == 'missing_reason':
                dim['evidence'].pop()
            else:
                dim['evidence'][-1]['part'] = dim['evidence'][0]['part']
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare(data, ROOT)

    def test_legacy_keeps_three_part_scores_and_is_labelled(self):
        data = annual_fixture()
        data['blue']['dimensions']['sidelane']['parts'] = dict(clear=9, duel_safety=5, rotation=8)
        result = compare(data, ROOT)
        self.assertEqual(result['dimension_models']['sidelane'], LEGACY_SIDELANE_MODEL)
        self.assertEqual(result['dimension_labels']['sidelane'], '带线能力（旧口径）')
        self.assertAlmostEqual(result['blue']['scores_0_10']['sidelane'], 7.1)
        self.assertEqual(result['dimension_part_weights']['sidelane'], dict(clear=.3, duel_safety=.4, rotation=.3))

    def test_mixed_models_rejected_and_missing_side_stays_pending(self):
        data = operations_fixture()
        data['red']['dimensions']['sidelane'] = annual_fixture()['red']['dimensions']['sidelane']
        with self.assertRaisesRegex(ValueError, '不可混用'):
            compare(data, ROOT)
        del data['red']['dimensions']['sidelane']
        result = compare(data, ROOT)
        self.assertEqual(result['dimension_labels']['sidelane'], '运营能力')
        self.assertEqual(result['blue']['scores_0_10']['sidelane'], 7)
        self.assertIsNone(result['red']['points']['sidelane'])
        self.assertEqual(result['score_prediction']['status'], 'pending')

    def test_full_scale_preserves_four_point_cap_and_exchange_symmetry(self):
        data = operations_fixture()
        data['blue']['dimensions']['sidelane']['parts'] = {key:10 for key in OPERATIONS_PARTS}
        data['red']['dimensions']['sidelane']['parts'] = {key:0 for key in OPERATIONS_PARTS}
        result = compare(data, ROOT)
        self.assertEqual(result['blue']['points']['sidelane'], 4)
        self.assertEqual(result['red']['points']['sidelane'], 0)
        data['blue'], data['red'] = data['red'], data['blue']
        swapped = compare(data, ROOT)
        self.assertEqual(result['score_prediction']['blue_percent'] + swapped['score_prediction']['blue_percent'], 100)

    def test_report_metadata_and_readout_follow_actual_model(self):
        for data, label in ((operations_fixture(), '运营能力'), (annual_fixture(), '带线能力（旧口径）')):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'report.html'
                render(data, path, ROOT)
                html = path.read_text(encoding='utf8')
                payload = json.loads(html.split('<script id="report-data" type="application/json">')[1].split('</script>')[0])
                self.assertEqual(payload['comparison']['dimension_labels']['sidelane'], label)
                readout = next(d for d in payload['assessment']['dimension_readout'] if d['key'] == 'sidelane')
                self.assertEqual(readout['title'], label)
                self.assertTrue(payload['comparison']['dimension_notes']['sidelane'])


if __name__ == '__main__':
    unittest.main()
