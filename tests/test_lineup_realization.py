import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from lineup_realization import review_realization
from score_bp import compare


def sample():
    case = json.loads((ROOT / 'references/data/example-matchup-annual-coach.json').read_text(encoding='utf8'))
    result = {'version':'lineup-realization-v1', 'method':'analyst_estimate',
              'shared_state':'双方正常发育，经济相近，关键技能可用。', 'limits':['未校准的条件性估计。']}
    for side in ('blue','red'):
        result[side] = {hero:dict(role=role,percent=75,range=[65,85],reason='有配合也有反制',
            duty='本局职责',benefit='队友先手创造机会',constraint='对方仍可反制',swing='关键控制已交后上浮')
            for role,hero in case[side]['roles'].items()}
    case['lineup_realization'] = result
    return case


class RealizationTests(unittest.TestCase):
    def test_old_input_remains_optional_and_input_is_not_mutated(self):
        case=sample(); original=copy.deepcopy(case)
        self.assertFalse(review_realization(case)['calibrated'])
        self.assertEqual(case,original)
        case.pop('lineup_realization')
        self.assertIsNone(review_realization(case))

    def test_strength_axes_and_team_scores_are_independent(self):
        case=sample(); baseline=compare(case,ROOT)
        for rows in (case['lineup_realization']['blue'],case['lineup_realization']['red']):
            for row in rows.values(): row.update(percent=0,range=[0,10])
        review_realization(case)
        self.assertEqual(compare(case,ROOT),baseline)
        for row in case['lineup_realization']['blue'].values(): row.update(percent=100,range=[90,100])
        review_realization(case)
        self.assertEqual(compare(case,ROOT),baseline)

    def test_unknown_is_distinct_from_zero(self):
        case=sample(); hero=next(iter(case['lineup_realization']['blue']))
        case['lineup_realization']['blue'][hero]={'role':case['lineup_realization']['blue'][hero]['role'],
            'percent':None,'range':None,'reason':'缺关键机制，无法估计'}
        self.assertIsNone(review_realization(case)['blue'][hero]['percent'])

    def test_invalid_precision_ranges_and_missing_evidence_rejected(self):
        for change in ({'percent':True},{'percent':83.7},{'percent':105},{'range':[80,90]},
                       {'range':[75,75]},{'range':[-5,85]},{'benefit':''},
                       {'sources':[{'title':'无效来源','url':'javascript:alert(1)'}]}):
            case=sample(); row=next(iter(case['lineup_realization']['blue'].values()));row.update(change)
            with self.subTest(change=change), self.assertRaises(ValueError): review_realization(case)

    def test_wrong_hero_or_role_cannot_silently_attach(self):
        case=sample(); rows=case['lineup_realization']['blue']; rows['错认英雄']=rows.pop(next(iter(rows)))
        with self.assertRaises(ValueError): review_realization(case)
        case=sample(); next(iter(case['lineup_realization']['blue'].values()))['role']='错误分路'
        with self.assertRaises(ValueError): review_realization(case)

    def test_mirrored_heroes_have_side_specific_values(self):
        case=sample(); case['mode']='ultimate';case['red']['roles']=copy.deepcopy(case['blue']['roles'])
        case['lineup_realization']['red']=copy.deepcopy(case['lineup_realization']['blue'])
        hero=next(iter(case['lineup_realization']['red']))
        case['lineup_realization']['red'][hero].update(percent=90,range=[80,100])
        result=review_realization(case)
        self.assertEqual(result['blue'][hero]['percent'],75)
        self.assertEqual(result['red'][hero]['percent'],90)


if __name__ == '__main__': unittest.main()
