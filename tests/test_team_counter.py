"""检验同一依据的派生与隔离；这些测试不判定战术文本是否正确。"""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from team_counter import resolve_team_counter
from score_bp import compare, annual_compare
from render_report import render
from report_provenance import build_context
from matchup_win_rate import estimate_matchup


def sample():
    case = json.loads((ROOT / 'references/data/example-matchup-annual-coach.json').read_text(encoding='utf8'))
    heroes = {side: list(case[side]['roles'].values()) for side in ('blue', 'red')}
    state = '双方同等经济，五人到场，视野待争夺，关键技能可用；这是结构测试数据。'
    effects = []
    resources = {}
    for side, enemy in [('blue','red'),('red','blue')]:
        resources[side+'-ult'] = dict(side=side, hero=heroes[side][0], slot='大招')
        effects.append(dict(id=side+'-effect', side=side, kind='system', actors=heroes[side], targets=heroes[enemy],
            target_mode='distributed_pressure', primary_dimension='counter', label=side+'测试交互',
            short_condition='须先争取位置', mechanism='测试双方作用范围，不能视为真实机制结论。',
            condition='双方均有回应机会', response='对方可以改变站位与技能分配',
            net_effect='回应后的限制仍需人工评议，这里仅检查引用。', constraint='不可重复占用同一个关键资源',
            source_url='https://example.org/fixture', sources=[dict(title='结构测试占位来源',url='https://example.org/fixture')],
            resource_tokens=[side+'-ult']))
    branch = dict(id='S1-B1', condition='比较双方从同一起点进入', outcome='unresolved', conclusion='无战术结论',
        effect_refs=[e['id'] for e in effects], resource_claims=[dict(token=t,purpose='一次主要任务') for t in resources])
    case['assessment'] = dict(version='kpl-bp-review-v6-20261031', score_use='audit_only', verdict='结构测试',
        short_verdict='结构测试', basis='只检查结构', confidence_note='不验证战术', blockers=['无战术效度'],
        hero_notes={h:'结构测试备注' for hs in heroes.values() for h in hs}, dimension_readout=[], effect_ledger=effects,
        common_scenarios=[dict(id='S1',title='共同基准',shared_state=state,resources='各一次',blue_action='先争位置',
            red_action='合理回应',increment='检查共享资源',branches=[branch])])
    case['lineup_realization'] = dict(version='lineup-realization-v1', method='analyst_estimate',
        baseline_scenario='S1', shared_state=state, limits=['结构测试，未校准'])
    case['team_counter'] = dict(version='team-counter-v1', method='analyst_estimate', baseline_scenario='S1',
        verdict='结构测试',short_verdict='结构测试',basis='测试数据，不用于战术判断',resources=resources,
        overview_effects=['blue-effect','red-effect'])
    for side in heroes:
        case[side].pop('counter_links',None)
        case[side]['dimensions'] = {}
        case['team_counter'][side] = {part:dict(score=7.5 if side=='blue' else 6.5,
            reason='在同一共同状态下检查回应后剩余影响的引用与算数。', effect_refs=[side+'-effect'], scenario_refs=['S1'])
            for part in ('core_denial','interactions','cost')}
        case['lineup_realization'][side] = {h:dict(role=role,percent=75,range=[65,85], reason='条件性估计',
            duty='本局职责',benefit='队友帮助',constraint='对手回应与代价',swing='随同一场景变化',
            effect_refs=[side+'-effect'],scenario_refs=['S1']) for role,h in case[side]['roles'].items()}
    return case


def sample_v2():
    case = sample()
    case['team_counter']['version'] = 'team-counter-v2'
    return case


def add_scene(case, sid='S2'):
    scene = copy.deepcopy(case['assessment']['common_scenarios'][0])
    scene['id'] = sid
    for i, branch in enumerate(scene['branches']):
        branch['id'] = sid + '-B' + str(i + 1)
    case['assessment']['common_scenarios'].append(scene)
    return scene


class TeamCounterV2Tests(unittest.TestCase):
    def test_v2_default_committed_and_explicit_audit_indexes(self):
        case = sample_v2(); original = copy.deepcopy(case)
        resolved, audit = resolve_team_counter(case)
        self.assertEqual(case, original)
        for effect in audit['effects']:
            self.assertEqual(effect['branch_refs'], ['S1-B1'])
            self.assertEqual(effect['scenario_refs'], ['S1'])
            self.assertEqual(effect['context_branch_refs'], [])
            self.assertEqual(effect['context_scenario_refs'], [])
        self.assertEqual(resolved['blue']['dimensions']['counter']['parts']['cost'], 7.5)

    def test_mutually_exclusive_resource_union_rejected_only_for_v2(self):
        case = sample_v2()
        effect = case['assessment']['effect_ledger'][0]
        case['team_counter']['resources']['blue-second'] = dict(
            side='blue', hero=effect['actors'][0], slot='另一关键技能')
        effect['resource_tokens'].append('blue-second')
        first = case['assessment']['common_scenarios'][0]['branches'][0]
        second = copy.deepcopy(first); second['id'] = 'S1-B2'
        second['resource_claims'] = [dict(token='blue-second', purpose='另一互斥分支只用另一技能'),
                                     dict(token='red-ult', purpose='对方正常回应')]
        case['assessment']['common_scenarios'][0]['branches'].append(second)
        with self.assertRaisesRegex(ValueError, '同一分支同时可用'):
            resolve_team_counter(case)
        case['team_counter']['version'] = 'team-counter-v1'
        resolve_team_counter(case)

    def test_spent_unavailable_and_invalid_states_cannot_support_actual_effect(self):
        for state in ('spent', 'unavailable', 'unknown', None, []):
            case = sample_v2()
            case['assessment']['common_scenarios'][0]['branches'][0]['resource_claims'][0]['state'] = state
            with self.subTest(state=state), self.assertRaises(ValueError):
                resolve_team_counter(case)

    def test_active_in_rejects_expired_actual_but_unrestricted_cross_stage_is_legal(self):
        case = sample_v2(); add_scene(case)
        resolve_team_counter(case)
        for effect in case['assessment']['effect_ledger']:
            effect['active_in'] = ['S1', 'S2']
        resolve_team_counter(case)
        case['assessment']['effect_ledger'][0]['active_in'] = ['S2']
        with self.assertRaisesRegex(ValueError, '允许实际支撑'):
            resolve_team_counter(case)

    def test_active_in_invalid_references_and_duplicates_rejected(self):
        for value in (['missing'], ['S1', 'S1'], 'S1', None, [1]):
            case = sample_v2(); case['assessment']['effect_ledger'][0]['active_in'] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                resolve_team_counter(case)

    def test_context_only_effects_need_no_reallocation_and_allow_no_actual_effects(self):
        case = sample_v2()
        branch = case['assessment']['common_scenarios'][0]['branches'][0]
        branch['context_effect_refs'] = branch['effect_refs']; branch['effect_refs'] = []
        branch['resource_claims'] = []
        for effect in case['assessment']['effect_ledger']:
            effect['active_in'] = []
        for side in ('blue', 'red'):
            rows = list(case['team_counter'][side].values()) + list(case['lineup_realization'][side].values())
            for row in rows:
                row['context_effect_refs'] = row['effect_refs']; row['effect_refs'] = []
        resolved, audit = resolve_team_counter(case)
        self.assertEqual(audit['scores_0_10']['blue'], 7.5)
        self.assertEqual(resolved['blue']['dimensions']['counter']['evidence'][0]['context_effect_refs'], ['blue-effect'])
        for effect in audit['effects']:
            self.assertEqual(effect['branch_refs'], [])
            self.assertEqual(effect['scenario_refs'], [])
            self.assertEqual(effect['context_branch_refs'], ['S1-B1'])
            self.assertEqual(effect['context_scenario_refs'], ['S1'])
        # 已交和不可用声明可解释背景，不是重新施放。
        branch['resource_claims'] = [dict(token='blue-ult', purpose='此前已经交出', state='spent'),
                                     dict(token='red-ult', purpose='当前不可用', state='unavailable')]
        resolve_team_counter(case)

    def test_context_and_actual_references_are_disjoint_and_typed(self):
        case = sample_v2(); branch = case['assessment']['common_scenarios'][0]['branches'][0]
        branch['context_effect_refs'] = ['blue-effect']
        with self.assertRaisesRegex(ValueError, '同时作为实际和背景'):
            resolve_team_counter(case)
        case = sample_v2(); row = case['team_counter']['blue']['cost']
        row['context_effect_refs'] = row['effect_refs']; row['effect_refs'] = []
        with self.assertRaisesRegex(ValueError, '引用类型不符'):
            resolve_team_counter(case)
        case = sample_v2(); row = case['team_counter']['blue']['cost']
        row['context_effect_refs'] = row['effect_refs']
        with self.assertRaisesRegex(ValueError, '同时作为实际和背景'):
            resolve_team_counter(case)

    def test_scoring_reference_must_exist_in_the_cited_scene(self):
        case = sample_v2(); second = add_scene(case)
        extra = copy.deepcopy(case['assessment']['effect_ledger'][0]); extra['id'] = 'S2-only'
        case['assessment']['effect_ledger'].append(extra)
        second['branches'][0]['effect_refs'].append(extra['id'])
        case['team_counter']['blue']['cost']['effect_refs'] = [extra['id']]
        with self.assertRaisesRegex(ValueError, '不属于引用场景'):
            resolve_team_counter(case)

    def test_baseline_and_same_hero_must_have_one_joint_witness(self):
        case = sample_v2(); second = add_scene(case)
        hero = list(case['blue']['roles'].values())[1]
        first = case['assessment']['effect_ledger'][0]
        first['actors'] = [h for h in first['actors'] if h != hero]
        later = copy.deepcopy(first); later.update(id='later-hero', actors=[hero])
        case['assessment']['effect_ledger'].append(later)
        second['branches'][0]['effect_refs'].append(later['id'])
        row = case['lineup_realization']['blue'][hero]
        row.update(effect_refs=[first['id'], later['id']], scenario_refs=['S1', 'S2'])
        with self.assertRaisesRegex(ValueError, hero):
            resolve_team_counter(case)
        # 加一条真正涉及本人的基准背景，便可支持同一基准的发挥率。
        baseline = case['assessment']['common_scenarios'][0]['branches'][0]
        baseline['context_effect_refs'] = [later['id']]
        row.update(effect_refs=[first['id']], context_effect_refs=[later['id']])
        resolve_team_counter(case)

    def test_opponent_actual_effect_can_support_constraints_without_same_side_rule(self):
        case = sample_v2()
        for row in case['team_counter']['blue'].values():
            row['effect_refs'] = ['red-effect']
        for row in case['lineup_realization']['blue'].values():
            row['effect_refs'] = ['red-effect']
        resolve_team_counter(case)

    def test_exact_counter_tie_uses_tolerance_and_swap_preserves_scores(self):
        case = sample_v2()
        for side, values in [('blue', (6, 6.5, 8)), ('red', (6.5, 7, 6))]:
            for part, value in zip(('core_denial', 'interactions', 'cost'), values):
                case['team_counter'][side][part]['score'] = value
        _, audit = resolve_team_counter(case)
        self.assertEqual(audit['direction'], 'close')
        case = sample_v2(); _, original = resolve_team_counter(case)
        for container in (case, case['team_counter'], case['lineup_realization']):
            container['blue'], container['red'] = container['red'], container['blue']
        for row in case['team_counter']['resources'].values():
            row['side'] = 'red' if row['side'] == 'blue' else 'blue'
        for row in case['assessment']['effect_ledger']:
            row['side'] = 'red' if row['side'] == 'blue' else 'blue'
        _, swapped = resolve_team_counter(case)
        self.assertEqual(swapped['direction'], 'red')
        self.assertEqual(swapped['scores_0_10']['blue'], original['scores_0_10']['red'])
        self.assertEqual(swapped['scores_0_10']['red'], original['scores_0_10']['blue'])

    def test_v2_numeric_boundaries_and_pending_keep_original_scoring_contract(self):
        for value in (0, .5, 10):
            case = sample_v2()
            for row in case['team_counter']['blue'].values(): row['score'] = value
            _, audit = resolve_team_counter(case)
            self.assertAlmostEqual(audit['scores_0_10']['blue'], value)
        for value in (True, -.5, 10.5, .1, float('nan'), float('inf')):
            case = sample_v2(); case['team_counter']['blue']['cost']['score'] = value
            with self.subTest(value=value), self.assertRaises(ValueError): resolve_team_counter(case)
        case = sample_v2(); case['team_counter']['blue'] = None
        _, audit = resolve_team_counter(case)
        self.assertIsNone(audit['scores_0_10']['blue'])
        self.assertEqual(audit['direction'], 'unresolved')

    def test_v1_does_not_gain_v2_indexes_or_state_semantics(self):
        case = sample(); _, before = resolve_team_counter(case)
        branch = case['assessment']['common_scenarios'][0]['branches'][0]
        branch['resource_claims'][0]['state'] = 'spent'
        _, after = resolve_team_counter(case)
        self.assertEqual(before['effects'], after['effects'])
        self.assertEqual(before['scores_0_10'], after['scores_0_10'])
        self.assertNotIn('context_branch_refs', after['effects'][0])
        self.assertNotIn('context_scenario_refs', after['effects'][0])


class TeamCounterTests(unittest.TestCase):
    def test_derived_graph_and_score_share_source_without_mutation(self):
        case=sample(); original=copy.deepcopy(case)
        resolved,audit=resolve_team_counter(case)
        self.assertEqual(case,original)
        for side in ('blue','red'):
            effect=next(e for e in case['assessment']['effect_ledger'] if e['side']==side)
            self.assertEqual(resolved[side]['counter_links'][0]['net_effect'],effect['net_effect'])
            self.assertEqual(audit['scores_0_10'][side],7.5 if side=='blue' else 6.5)
        self.assertFalse(audit['calibrated'])

    def test_duplicate_manual_graph_or_rating_rejected(self):
        for key in ('counter_links','counter'):
            case=sample()
            if key=='counter': case['blue']['dimensions'][key]={}
            else: case['blue'][key]=[]
            with self.subTest(key=key),self.assertRaises(ValueError): resolve_team_counter(case)

    def test_invalid_references_and_team_direction_rejected(self):
        variants=[]
        case=sample(); case['team_counter']['blue']['cost']['effect_refs']=['missing'];variants.append(case)
        case=sample(); case['lineup_realization']['shared_state']='另一套更有利的起点';variants.append(case)
        case=sample(); case['assessment']['effect_ledger'][0]['targets']=list(case['blue']['roles'].values());variants.append(case)
        case=sample(); case['team_counter']['overview_effects']=['blue-effect'];variants.append(case)
        case=sample(); case['assessment']['common_scenarios'][0]['branches'][0]['effect_refs']=[];variants.append(case)
        case=sample(); case['team_counter']['blue']['cost']['scenario_refs']=['missing'];variants.append(case)
        for i,case in enumerate(variants):
            with self.subTest(i=i),self.assertRaises(ValueError): resolve_team_counter(case)

    def test_unknown_or_double_allocated_resources_rejected_but_branches_can_reuse(self):
        case=sample(); branch=case['assessment']['common_scenarios'][0]['branches'][0]
        next_branch=copy.deepcopy(branch);next_branch['id']='S1-B2'
        case['assessment']['common_scenarios'][0]['branches'].append(next_branch)
        resolve_team_counter(case)
        branch['resource_claims'].append(copy.deepcopy(branch['resource_claims'][0]))
        with self.assertRaises(ValueError): resolve_team_counter(case)
        case=sample(); case['team_counter']['resources']['alias']=copy.deepcopy(case['team_counter']['resources']['blue-ult'])
        with self.assertRaises(ValueError): resolve_team_counter(case)
        case=sample(); case['assessment']['common_scenarios'][0]['branches'][0]['resource_claims'][0]['token']='unknown'
        with self.assertRaises(ValueError): resolve_team_counter(case)

    def test_numeric_bounds_precision_and_other_dimension_refs(self):
        for value in (True, float('nan'), float('inf'), -1, 11, 7.31):
            case=sample();case['team_counter']['blue']['cost']['score']=value
            with self.subTest(value=value),self.assertRaises(ValueError): resolve_team_counter(case)
        case=sample();case['blue']['dimensions']['synergy']={'parts':{'sequence':7,'economy':7},'evidence':[{
            'id':'synergy','status':'inference','claim':'单独抄来的旧说明，没有连接共同效果记录。'}]}
        with self.assertRaises(ValueError): resolve_team_counter(case)

    def test_realization_cannot_attach_unrelated_effect_for_same_side_hero(self):
        case=sample(); first,second=list(case['blue']['roles'].values())[:2]
        case['assessment']['effect_ledger'][0]['actors']=[first]
        with self.assertRaisesRegex(ValueError,second): resolve_team_counter(case)

    def test_strength_statistics_and_realization_are_isolated(self):
        case=sample();baseline=compare(case,ROOT)
        stats=estimate_matchup(case,build_context(case,ROOT),ROOT)
        for row in case['lineup_realization']['blue'].values():row.update(percent=0,range=[0,10])
        self.assertEqual(compare(case,ROOT),baseline)
        case['team_counter']['blue']['core_denial']['score']=2
        changed=compare(case,ROOT)
        self.assertNotEqual(changed['blue']['scores_0_10']['counter'],baseline['blue']['scores_0_10']['counter'])
        for side in ('blue','red'):
            self.assertEqual(changed[side]['hero_profiles'],baseline[side]['hero_profiles'])
            self.assertEqual(changed[side]['strength_points'],baseline[side]['strength_points'])
        self.assertEqual(estimate_matchup(case,build_context(case,ROOT),ROOT),stats)

    def test_cli_compare_and_render_use_same_counter(self):
        case=sample(); comparison=annual_compare(case,ROOT)
        self.assertEqual(comparison,compare(case,ROOT))
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)/'report.html';render(case,output,ROOT)
            html=output.read_text(encoding='utf8')
            marker='<script id="report-data" type="application/json">'
            payload=json.loads(html.split(marker,1)[1].split('</script>',1)[0])
            self.assertEqual(payload['team_counter'],comparison['team_counter'])
            for side in ('blue','red'):
                self.assertEqual(payload['comparison'][side]['counter_links'],comparison[side]['counter_links'])

    def test_old_optional_contract_unchanged(self):
        case=sample();case.pop('team_counter')
        resolved,audit=resolve_team_counter(case)
        self.assertEqual(resolved,case);self.assertIsNone(audit)
        self.assertNotIn('team_counter',compare(case,ROOT))

    def test_no_confirmed_effects_remains_pending_without_inventing_arrows_or_zero(self):
        case=sample();case['assessment']['effect_ledger']=[]
        branch=case['assessment']['common_scenarios'][0]['branches'][0]
        branch.update(effect_refs=[],resource_claims=[])
        case['team_counter'].update(resources={},overview_effects=[],blue=None,red=None)
        for side in ('blue','red'):
            for row in case['lineup_realization'][side].values():
                row.update(percent=None,range=None,effect_refs=[],scenario_refs=['S1'])
        result=compare(case,ROOT)
        self.assertEqual(result['team_counter']['direction'],'unresolved')
        for side in ('blue','red'):
            self.assertIsNone(result[side]['scores_0_10']['counter'])
            self.assertEqual(result[side]['counter_links'],[])


if __name__=='__main__':unittest.main()
