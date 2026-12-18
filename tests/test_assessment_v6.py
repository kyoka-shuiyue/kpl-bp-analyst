import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from assessment_review import review_assessment
from render_report import render
from report_provenance import build_context
from score_bp import compare


def fixture():
    data=json.loads((ROOT/'references/data/example-matchup-v6-20261031.json').read_text(encoding='utf8'))
    data['statistics_snapshot']='2026-10-30-source-through-2026-10-29'
    return data


def unscored():
    data=fixture()
    data['formula_version']='kpl-bp-v6-20261031'
    data['assessment'].pop('legacy_audit',None)
    for side in ('blue','red'):
        for key in ('hero_profiles','dimensions'):data[side].pop(key,None)
    return data


class AssessmentTests(unittest.TestCase):
    def test_structure_success_cannot_claim_model_validation(self):
        result=review_assessment(fixture())
        self.assertTrue(result['structure_checked'])
        for key in ('weights_validated','mechanisms_validated','prediction_validated'):
            self.assertFalse(result[key])

    def test_empty_counter_relations_do_not_force_invented_counters(self):
        data=fixture()
        for side in ('blue','red'):data[side]['counter_links']=[]
        result=compare(data)
        self.assertEqual(result['blue']['counter_links'],[])

    def test_duplicate_resource_in_one_branch_is_rejected(self):
        data=fixture()
        branch=data['assessment']['common_scenarios'][0]['branches'][0]
        branch['resource_claims'].append(copy.deepcopy(branch['resource_claims'][0]))
        with self.assertRaises(ValueError):review_assessment(data)

    def test_alternative_branches_may_use_same_resource(self):
        data=fixture()
        branches=data['assessment']['common_scenarios'][1]['branches']
        self.assertEqual(branches[0]['resource_claims'][0]['token'],branches[1]['resource_claims'][0]['token'])
        review_assessment(data)

    def test_missing_shared_state_foreign_hero_probability_and_fake_pass_are_rejected(self):
        mutations=[
            lambda a:a['common_scenarios'][0].pop('shared_state'),
            lambda a:a['hero_notes'].update({'未上场英雄':'不可捏造'}),
            lambda a:a['common_scenarios'][0]['branches'][0].update(probability=.6),
            lambda a:a.update(score_use='validated'),
            lambda a:a['effect_ledger'].append(copy.deepcopy(a['effect_ledger'][0])),
        ]
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                data=fixture();mutate(data['assessment'])
                with self.assertRaises(ValueError):review_assessment(data)

    def test_unscored_v6_needs_no_fabricated_m_and_preserves_statistics(self):
        data=unscored();review_assessment(data)
        context=build_context(data,ROOT)
        self.assertEqual(context['heroes']['red']['宫本武藏']['picks'],3)
        self.assertEqual(context['heroes']['red']['宫本武藏']['wins'],0)
        self.assertEqual(context['heroes']['red']['元流之子·射手']['picks'],28)
        self.assertEqual(context['heroes']['red']['元流之子·射手']['strength_source'],'not_scored')
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'report.html'
            audit=Path(directory)/'audit'
            render(data,path,skill_dir=ROOT,audit_dir=audit)
            result=json.loads((audit/'report.comparison.json').read_text(encoding='utf8'))
            self.assertNotIn('total',result['blue'])
            self.assertNotIn('blue_estimate_percent',result)
            self.assertEqual(result['blue']['hero_profiles'],{})
            self.assertTrue((audit/'report.assessment.json').exists())

    def test_unscored_v6_rejects_wrong_side_relationship(self):
        data=unscored()
        data['blue']['counter_links'][0]['actors']=[data['red']['roles']['对抗路']]
        with self.assertRaises(ValueError):review_assessment(data)


if __name__=='__main__':unittest.main()
