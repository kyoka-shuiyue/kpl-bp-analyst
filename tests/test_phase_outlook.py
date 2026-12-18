import copy
import json
from pathlib import Path
import re
import tempfile
import unittest

from test_score_prediction import ROOT, annual_fixture
from phase_outlook import build_phase_outlook
from render_report import render
from score_bp import LABELS, PARTS, RADAR, SUPPLEMENT, compare

CAPS = {**RADAR, **SUPPLEMENT}


def reference(blue=7, red=6):
    return {'dimension_labels':LABELS,
            'blue':{'scores_0_10':{'strength':blue}},'red':{'scores_0_10':{'strength':red}}}


def window(blue=7, red=6):
    return {'state':'双方经济与塔况相近，中线尚待处理。','swing':'丢失侧面视野会迫使后排后撤。',
            'indicators':{k:dict(blue=blue,red=red,reason='双方清线后到位的路径与成本不同。')
                          for k in CAPS if k!='strength'},
            'judgment':{s:dict(feasible=v,response=v,plan='先处理边线再集合争塔，保留第二轮推进入口。',
                               after_reply='对方回撤时可以控住地图，但换边后的下一波仍要有人回防。')
                        for s,v in [('blue',blue),('red',red)]}}


def form(**windows):
    return {'version':'even-state-v1','windows':windows}


def rate(value, ratings=None):
    return build_phase_outlook(value, reference() if ratings is None else ratings, CAPS, PARTS['mid_late'])


class PhaseOutlookTests(unittest.TestCase):
    def test_anchors_and_remaining_horizon_weights(self):
        w=window()
        w['judgment']['blue'].update(feasible=10,response=0)
        r=rate(form(early=w,mid=window(),late=window()))
        self.assertEqual(r['target'],'final_game_win')
        self.assertEqual([(s['start_minute'],s['end_minute'],s['anchor_minute']) for s in r['windows']],
                         [(0,12,6),(12,18,12),(18,None,18)])
        early=r['windows'][0]
        self.assertEqual(early['blue']['indicator_points'],49)
        self.assertEqual(early['blue']['judgment_points'],18)
        self.assertEqual(early['red']['total'],60)
        self.assertAlmostEqual(early['blue_percent_unrounded'],100*67/127)
        self.assertEqual(r['calibrated'],False)

    def test_each_point_is_independent_and_sides_are_symmetric(self):
        a=rate(form(early=window(8.14,4.39),mid=window(1,9),late=window(4,4)))
        b=rate(form(early=window(4.39,8.14),mid=window(9,1),late=window(4,4)),reference(6,7))
        for w,v in zip(a['windows'],b['windows']):
            self.assertAlmostEqual(w['red_percent_unrounded'],v['blue_percent_unrounded'])
            self.assertEqual(w['blue_percent'],v['red_percent'])
            self.assertAlmostEqual(w['red_percent']+w['blue_percent'],100)
        self.assertGreater(a['windows'][0]['blue_percent'],50)
        self.assertLess(a['windows'][1]['blue_percent'],50)
        other=rate(form(early=window(0,10),mid=window(1,9),late=window(4,4)))
        self.assertEqual(other['windows'][1:],a['windows'][1:])

    def test_unavailable_data_only_marks_affected_windows(self):
        w=window()
        del w['indicators']['synergy']['red']
        table=rate(form(early=w,late=window()))['windows']
        self.assertEqual([r['status'] for r in table],['pending','pending','estimated'])
        self.assertIn(LABELS['synergy'],table[0]['reason'])
        self.assertNotIn('blue_percent',table[0])
        table=rate(form(early={'pending_reason':'缺本时点的装备信息。'},mid=window()),reference(None,8))['windows']
        self.assertIn('装备',table[0]['reason'])
        self.assertIn(LABELS['strength'],table[1]['reason'])
        self.assertNotIn('red_percent',table[1])

    def test_tie_and_zero_have_symmetric_display(self):
        tied=rate(form(mid=window(0,0)),reference(0,0))['windows'][1]
        edge=rate(form(mid=window(0,10)),reference(0,10))['windows'][1]
        self.assertEqual((tied['blue_percent'],tied['red_percent']),(50,50))
        self.assertEqual((edge['blue_percent'],edge['red_percent']),(0,100))

    def test_invalid_input_cannot_supply_odds_or_override_bounds(self):
        for grade in (True,11,-0.01,float('nan'),float('inf'),'7'):
            with self.subTest(grade=grade),self.assertRaises(ValueError):
                rate(form(mid=window(grade,5)))
        for bad in ({'version':'future','windows':{}},form(overtime=window()),
                    form(mid={**window(),'blue_percent':60}),form(mid={**window(),'anchor_minute':14}),
                    form(mid={**window(),'pending_reason':'混合输入'})):
            with self.subTest(bad=list(bad)),self.assertRaises(ValueError):
                rate(bad)

    def test_comparison_reporting_and_legacy_compatibility(self):
        data=annual_fixture()
        old=compare(data,ROOT)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            render(data,root/'old.html',ROOT)
            self.assertNotIn('id="phase-strip-label"',(root/'old.html').read_text(encoding='utf8'))
            data['phase_outlook']=form(early=window(),mid=window(3,9))
            original=copy.deepcopy(data)
            new=compare(data,ROOT)
            phases=new.pop('phase_outlook')
            self.assertEqual(old,new)
            self.assertEqual(data,original)
            render(data,root/'new.html',ROOT,audit_dir=root/'audit')
            html=(root/'new.html').read_text(encoding='utf8')
            payload=json.loads(re.search(r'<script id="report-data" type="application/json">(.*?)</script>',html,re.S)[1])
            self.assertEqual(payload['comparison']['phase_outlook'],phases)
            self.assertEqual(json.loads((root/'audit/new.phase-outlook.json').read_text(encoding='utf8')),phases)
            self.assertIn('id="phase-strip-label"',html)
