import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gap_calibration import fit_gap_profile
from gap_release import make_release, make_scale_release, read_release
from gap_calibration import gap_probability
from score_bp import CAPS, build_score_prediction


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        train=[dict(game_id=str(i),series_id=str(i),blue_total=70+i,red_total=60,blue_won=True) for i in range(5)]
        self.profile=fit_gap_profile(train,training_cutoff='2020-01-01')
        self.metrics=dict(verified_through='2020-02-01',paired_games=5,old_hits=2,new_hits=3,old_brier=.25,new_brier=.24)
        self.assertTrue(self.profile['enabled'])

    def test_decision_date_separate_from_training_cutoff(self):
        release=make_release(self.profile,**self.metrics)
        for day in (None,'2020-01-02','2020-02-01'):
            self.assertEqual(read_release(release,day),(None,'release_not_yet_available'))
        self.assertEqual(read_release(release,'2020-02-02'),(self.profile,None))

    def test_direction_and_probability_both_required_and_summary_tampering_fails(self):
        for changes in (dict(new_hits=2),dict(new_brier=.26)):
            release=make_release(self.profile,**(self.metrics|changes))
            self.assertEqual(read_release(release,'2020-02-02'),(None,'independent_gate_not_met'))
        invalid=copy.deepcopy(release)
        invalid['accepted']=True
        with self.assertRaises(ValueError): read_release(invalid,'2020-02-02')


class FixedScoreScaleTests(unittest.TestCase):
    def setUp(self):
        scores = [dict(game_id=str(i), series_id=str(i), blue_total=70+i, red_total=60, blue_won=True) for i in range(4)]
        self.profile = fit_gap_profile(scores, training_cutoff='2020-02-01')
        self.dev = [dict(row, date='2020-02-01') for row in scores]
        self.check = [dict(row, date='2020-02-02', game_id='g'+row['game_id'], series_id='s'+row['series_id']) for row in scores]

    def test_same_winners_can_pass_only_after_check_date_and_reach_normal_scorer(self):
        release = make_scale_release(self.profile, self.dev, self.check)
        self.assertTrue(release['accepted'])
        self.assertEqual(read_release(release,'2020-02-02'),(None,'release_not_yet_available'))
        teams = {side:{'points':{k:cap*n/100 for k,cap in CAPS.items()}} for side,n in [('blue',70),('red',60)]}
        p = build_score_prediction(teams, model='outcome-gap-v1', profile=release, as_of='2020-02-03')
        self.assertAlmostEqual(p['blue_percent_unrounded'], 100*gap_probability(70,60,self.profile['k']))
        self.assertGreater(p['blue_percent_unrounded'],100*70/130)
        self.assertEqual(p['calibration']['reason'],'eligible_independent_scale')

    def test_brier_is_series_weighted_and_worse_or_sparse_evidence_falls_back(self):
        adverse = [dict(r, blue_won=False) for r in self.check]
        for records in [adverse, self.check[:3]]:
            release = make_scale_release(self.profile, self.dev, records)
            self.assertEqual(read_release(release,'2020-02-03'),(None,'independent_scale_not_supported'))
        rows = self.check + [dict(self.check[0],game_id='repeat',blue_won=False)]
        audit = make_scale_release(self.profile,self.dev,rows)['independent']
        for key,k in [('baseline_brier',0),('candidate_brier',self.profile['k'])]:
            errors = [(gap_probability(r['blue_total'],r['red_total'],k)-r['blue_won'])**2 for r in rows]
            self.assertAlmostEqual(audit[key], ((errors[0]+errors[-1])/2+sum(errors[1:-1]))/4)

    def test_rejects_mixed_dates_overlapping_series_changed_scores_and_tampering(self):
        for changes in [dict(date='2020-02-01'),dict(game_id='0'),dict(series_id='0'),dict(split='development')]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                make_scale_release(self.profile,self.dev,[self.check[0]|changes]+self.check[1:])
        with self.assertRaises(ValueError):
            make_scale_release(self.profile,[self.dev[0]|dict(red_total=10)]+self.dev[1:],self.check)
        release = make_scale_release(self.profile,self.dev,self.check)
        release['independent']['candidate_brier'] = 0
        with self.assertRaises(ValueError):
            read_release(release,'2020-02-03')
