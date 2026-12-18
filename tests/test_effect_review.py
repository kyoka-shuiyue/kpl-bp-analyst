import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from compare_weights import compare_weights
from effect_review import VERSION, credited_parts, validate_review
from score_bp import compare, PARTS
from test_team_counter import sample_v2

def case():
    m=sample_v2()
    m['prediction_model']='outcome-gap-v1'
    one=compare(m)
    bases={}
    for side in ('blue','red'):
        bases[side]={d:{'parts':dict(one[side]['dimensions'][d]['parts']),'basis':'剔除所选效果后仍有本方机制依据'} for d in ('counter','mid_late','objectives') if one[side]['points'][d] is not None}
    part=bases['blue']['counter']['parts']['core_denial']
    m['team_counter']['blue']['core_denial']['score']=part+.23 if part<9.77 else part-.23
    delta=m['team_counter']['blue']['core_denial']['score']-part
    m['effect_review']={'version':VERSION,'bases':bases,'effects':[{'id':'one','phase':'first_fight','subject':'守方后排','outcome':'失去一轮输出','owner':'blue/counter/core_denial',
        'delta':delta,'context':['red/counter'],'basis':'防守方后排让位至接应距离之外'}]}
    return m

class EffectReviewTests(unittest.TestCase):
    def test_single_continuous_change_reaches_formal_graph_and_radar(self):
        m=case();o=compare(m);r=m['effect_review'];b=r['bases']['blue']['counter']['parts']
        self.assertAlmostEqual(o['blue']['dimensions']['counter']['parts']['core_denial'],b['core_denial']+r['effects'][0]['delta'])
        self.assertAlmostEqual(o['blue']['points']['counter'],14/10*sum(b[k]*w for k,w in PARTS['counter'].items())+r['effects'][0]['delta']*.45*1.4)
        self.assertEqual(o['red']['dimensions']['counter']['parts'],r['bases']['red']['counter']['parts'])
        self.assertEqual(o['effect_review'],r)
    def test_duplicate_outcome_alias_across_sides_and_ownership_mismatch(self):
        m=case();r=m['effect_review']
        r['effects'].append(dict(r['effects'][0],id='another',owner='red/counter/cost',context=['blue/counter']))
        with self.assertRaises(ValueError):compare(m)
        r['effects'].pop();r['effects'][0]['delta']*=.5
        with self.assertRaises(ValueError):compare(m)
    def test_empty_ledger_signed_deltas_and_bounds(self):
        m=case();r=m['effect_review'];r['effects'][0]['delta']=-.17
        self.assertAlmostEqual(credited_parts(r,PARTS)['blue/counter']['core_denial'],r['bases']['blue']['counter']['parts']['core_denial']-.17)
        for delta in (False,float('inf'),-11):
            probe=copy.deepcopy(r);probe['effects'][0]['delta']=delta
            with self.assertRaises(ValueError):credited_parts(probe,PARTS)
        r['effects']=[]
        self.assertEqual(credited_parts(r,PARTS)['blue/counter'],r['bases']['blue']['counter']['parts'])
    def test_missing_base_context_and_historical_marker(self):
        m=case();del m['effect_review']['bases']['red']['counter']
        with self.assertRaises(ValueError):compare(m)
        m=case();m['rating_frame']={'version':'shared-start-linear-v1'}
        with self.assertRaises(ValueError):compare(m)
    def test_weights_normalized_once_pending_symmetric_and_zero(self):
        b={'indicator_points':56.,'judgment_points':15.};r={'indicator_points':42.,'judgment_points':21.}
        p={'status':'estimated','blue':b,'red':r};q=compare_weights(p);sw=compare_weights(dict(p,blue=r,red=b))
        self.assertAlmostEqual(q['70']['p'],71/134)
        self.assertAlmostEqual(q['60']['blue'],68)
        self.assertAlmostEqual(q['80']['blue'],74)
        for w in q:self.assertAlmostEqual(q[w]['p']+sw[w]['p'],1)
        self.assertEqual(compare_weights({'status':'pending'}),{})
        z={'indicator_points':0,'judgment_points':0}
        self.assertEqual(compare_weights(dict(p,blue=z,red=z))['70']['p'],.5)
