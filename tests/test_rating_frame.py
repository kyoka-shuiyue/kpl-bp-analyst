import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from rating_frame import VERSION, resolve_frame
from team_counter import resolve_team_counter
from score_bp import compare
from test_team_counter import sample_v2


def case_with_graph():
    case=sample_v2()
    case.update(prediction_model='outcome-gap-v1',rating_frame={'version':VERSION})
    state=resolve_frame({k:v for k,v in case.items() if k!='team_counter'})['starts']['first_fight']
    case['assessment']['common_scenarios'][0]['shared_state']=state
    case['lineup_realization']['shared_state']=state
    return case


class RatingFrameTests(unittest.TestCase):
    def test_continuous_counter_is_linear_in_annual_engine_and_graph(self):
        case=case_with_graph()
        scores=[]
        for mark in (0, 6.13, 6.67, 10):
            case['team_counter']['blue']['core_denial']['score']=mark
            out=compare(case)
            self.assertEqual(out['blue']['dimensions']['counter']['parts']['core_denial'],mark)
            self.assertEqual(out['rating_frame']['counter_phase'],'first_fight')
            scores.append(out['blue']['points']['counter'])
        self.assertAlmostEqual(scores[2]-scores[1],(.54)*14*.45/10)
        self.assertAlmostEqual(scores[3]-scores[0],14*.45)
        self.assertEqual(out['score_prediction']['status'],'pending')

    def test_recorded_exceptions_are_shared_by_both_teams(self):
        case={'rating_frame':{'version':VERSION,'overrides':{'opening':{'start':'已确认双方一级换野区','basis':'用户提供赛前阵型'}}},
              'prediction_model':'outcome-gap-v1','blue':{'dimensions':{'opening':{'scenario':{'trigger':'已确认双方一级换野区'}}}}}
        self.assertEqual(resolve_frame(case)['starts']['opening'],'已确认双方一级换野区')
        case['red']={'dimensions':{'opening':{'scenario':{'trigger':'红方已经反完野区'}}}}
        with self.assertRaises(ValueError):resolve_frame(case)
        del case['red'];del case['rating_frame']['overrides']['opening']['basis']
        with self.assertRaises(ValueError):resolve_frame(case)

    def test_full_graph_and_stage_must_share_start(self):
        case=case_with_graph()
        case['rating_frame'].update(counter_phase='mid_late',counter_reason='对位约束在中期才能成立')
        with self.assertRaises(ValueError):resolve_team_counter(case)
        scene=resolve_frame({k:v for k,v in case.items() if k!='team_counter'})['starts']['mid_late']
        case['assessment']['common_scenarios'][0]['shared_state']=case['lineup_realization']['shared_state']=scene
        self.assertEqual(compare(case)['rating_frame']['counter_phase'],'mid_late')

    def test_legacy_half_points_and_all_numeric_boundaries(self):
        case=case_with_graph()
        for value in (True,float('nan'),float('inf'),-1,10.01):
            with self.subTest(value=value):
                case['team_counter']['blue']['core_denial']['score']=value
                with self.assertRaises(ValueError):resolve_team_counter(case)
        case['team_counter']['blue']['core_denial']['score']=6.2
        del case['rating_frame']
        with self.assertRaises(ValueError):resolve_team_counter(case)
        self.assertIsNone(resolve_frame(case))

    def test_unknown_marker_and_unexplained_phase_are_rejected(self):
        case=case_with_graph()
        for changes in ({'version':'unknown'}, {'counter_phase':'opening'}, {'counter_phase':'typo'},{'extra':'typo'}):
            probe=copy.deepcopy(case);probe['rating_frame'].update(changes)
            with self.assertRaises(ValueError):compare(probe)
