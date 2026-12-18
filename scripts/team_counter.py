"""让五人克制图、条件评分和发挥率引用同一份效果记录；不验证战术真伪。"""
import copy
import math
from urllib.parse import urlparse

from assessment_review import review_assessment
from lineup_realization import review_realization

VERSION = 'team-counter-v1'
VERSION_V2 = 'team-counter-v2'
COUNTER_WEIGHTS = {'core_denial': .45, 'interactions': .35, 'cost': .20}
PART_LABELS = {'core_denial': '核心职责受限', 'interactions': '覆盖与持续', 'cost': '兑现成本'}
KINDS = {'direct', 'system', 'counterplay'}
TARGET_MODES = {'alternative_single_target', 'area_conditional', 'distributed_pressure'}


def require(ok, message):
    if not ok:
        raise ValueError('team_counter: ' + message)


def text(value, label):
    require(isinstance(value, str) and bool(value.strip()), label + '须有具体说明')


def refs(value, allowed, label, empty=False):
    require(isinstance(value, list) and (empty or bool(value)) and
            all(isinstance(v, str) for v in value) and len(value) == len(set(value)) and
            set(value) <= set(allowed), label + '含缺失、重复或无效引用')


def index_v2_effects(effects, scenes, resources):
    """实际引用逐分支核资源；背景只记录讨论，不预支技能或收益。"""
    for eid, effect in effects.items():
        if 'active_in' in effect:
            refs(effect['active_in'], scenes, eid + '/active_in', empty=True)
        effect['context_branch_refs'] = []
        effect['context_scenario_refs'] = []
    for sid, scene in scenes.items():
        for branch in scene['branches']:
            bid = branch['id']
            active = branch.get('effect_refs', [])
            context = branch.get('context_effect_refs', [])
            refs(active, effects, bid + '/effect_refs', empty=True)
            refs(context, effects, bid + '/context_effect_refs', empty=True)
            require(not set(active) & set(context), bid + '同一效果不可同时作为实际和背景引用')
            claims = branch['resource_claims']
            refs([claim['token'] for claim in claims], resources, bid + '/resources', empty=True)
            available = set()
            for claim in claims:
                state = claim.get('state', 'committed')
                require(state in ('committed', 'spent', 'unavailable'), bid + '/resource state无效')
                if state == 'committed':
                    available.add(claim['token'])
            for eid in active:
                effect = effects[eid]
                require('active_in' not in effect or sid in effect['active_in'],
                        bid + '/' + eid + '不在效果允许实际支撑的场景内')
                require(set(effect['resource_tokens']) <= available,
                        bid + '/' + eid + '的必要资源须在同一分支同时可用')
            for ids, branch_key, scene_key in ((active, 'branch_refs', 'scenario_refs'),
                                              (context, 'context_branch_refs', 'context_scenario_refs')):
                for eid in ids:
                    effects[eid][branch_key].append(bid)
                    if sid not in effects[eid][scene_key]:
                        effects[eid][scene_key].append(sid)
    for eid, effect in effects.items():
        require(bool(effect['branch_refs'] or effect['context_branch_refs']),
                eid + '未在任何实际或背景分支中讨论')


def resolve_team_counter(matchup):
    """旧输入不变；新输入拒绝并存手填克制图/分数，返回派生副本与审计记录。"""
    raw = matchup.get('team_counter')
    if raw is None:
        return matchup, None
    require(isinstance(raw, dict) and raw.get('version') in (VERSION, VERSION_V2), '版本或对象无效')
    v2 = raw['version'] == VERSION_V2
    continuous = False
    if 'effect_review' in matchup:
        from effect_review import VERSION as CREDIT_VERSION
        review = matchup['effect_review']
        require(v2 and isinstance(review,dict) and review.get('version')==CREDIT_VERSION
                and matchup.get('prediction_model')=='outcome-gap-v1' and 'rating_frame' not in matchup,
                '共用收益连续评分需配合 team-counter-v2 与原70/30预测')
        continuous = True
    if 'rating_frame' in matchup:
        from rating_frame import resolve_frame
        continuous = resolve_frame(matchup) is not None
    require(raw.get('method') == 'analyst_estimate', '仅支持条件性人工估计')
    assessment = review_assessment(matchup)
    realization = review_realization(matchup)
    require(assessment is not None and realization is not None, '需共同场景和十人发挥率')
    scenes = {s['id']: s for s in assessment['common_scenarios']}
    baseline = raw.get('baseline_scenario')
    require(isinstance(baseline, str) and baseline in scenes, '基准场景不存在')
    require(realization.get('baseline_scenario') == baseline and
            realization['shared_state'] == scenes[baseline]['shared_state'], '发挥率须使用同一基准场景')
    for field in ('verdict', 'short_verdict', 'basis'):
        text(raw.get(field), field)
    own = {s: set(matchup[s]['roles'].values()) for s in ('blue', 'red')}
    resources = raw.get('resources')
    require(isinstance(resources, dict), '需关键技能与职责的统一资源表；无可确认效果可为空')
    identities = set()
    for token, resource in resources.items():
        text(token, 'resource token')
        require(isinstance(resource, dict), '资源须为对象')
        side, hero = resource.get('side'), resource.get('hero')
        require(isinstance(side, str) and side in own and isinstance(hero, str) and hero in own[side], '资源英雄归属无效')
        text(resource.get('slot'), token + '/slot')
        identity = (side, hero, resource['slot'])
        require(identity not in identities, '同一英雄技能/职责不可换 token 重复登记')
        identities.add(identity)

    effects = {e['id']: copy.deepcopy(e) for e in assessment['effect_ledger']}
    for eid, effect in effects.items():
        side = effect.get('side')
        require(isinstance(side, str) and side in own, eid + '/side无效')
        enemy = 'red' if side == 'blue' else 'blue'
        refs(effect.get('actors'), own[side], eid + '/actors')
        refs(effect.get('targets'), own[enemy], eid + '/targets')
        require(effect.get('kind') in KINDS, eid + '/kind无效')
        require(effect.get('target_mode') in TARGET_MODES, eid + '/target_mode无效')
        for field in ('label', 'short_condition', 'mechanism', 'condition', 'response', 'net_effect', 'constraint'):
            text(effect.get(field), eid + '/' + field)
        sources = effect.get('sources')
        require(isinstance(sources, list) and bool(sources), eid + '/sources缺失')
        for source in sources:
            require(isinstance(source, dict), eid + '/source无效')
            text(source.get('title'), eid + '/source/title')
            url = source.get('url')
            require(isinstance(url, str) and urlparse(url).scheme in ('http', 'https') and
                    bool(urlparse(url).netloc), eid + '/source需HTTP(S)链接')
        refs(effect.get('resource_tokens'), resources, eid + '/resource_tokens')
        effect['branch_refs'] = []
        effect['scenario_refs'] = []

    if v2:
        index_v2_effects(effects, scenes, resources)
    else:
        # v1保留历史讨论引用及跨分支资源并集语义，不静默重评旧输入。
        used_resources = {eid: set() for eid in effects}
        for sid, scene in scenes.items():
            for branch in scene['branches']:
                bids = branch.get('effect_refs')
                refs(bids, effects, branch['id'] + '/effect_refs', empty=True)
                tokens = [claim['token'] for claim in branch['resource_claims']]
                refs(tokens, resources, branch['id'] + '/resources', empty=True)
                for eid in bids:
                    effects[eid]['branch_refs'].append(branch['id'])
                    if sid not in effects[eid]['scenario_refs']:
                        effects[eid]['scenario_refs'].append(sid)
                    used_resources[eid].update(tokens)
        for eid, effect in effects.items():
            require(bool(effect['branch_refs']), eid + '未在任何实际分支中讨论')
            require(set(effect['resource_tokens']) <= used_resources[eid], eid + '的关键资源未在对应分支分配')

    overview = raw.get('overview_effects')
    refs(overview, effects, 'overview_effects', empty=True)
    require(len(overview) <= 3, '首屏最多三条代表关系')
    active_sides = {e['side'] for e in effects.values()
                    if e['kind'] != 'counterplay' and (not v2 or e['branch_refs'])}
    require(active_sides <= {effects[eid]['side'] for eid in overview}, '首屏须覆盖有实质关系的双方')

    def evidence_refs(row, label, needs_baseline=False):
        require(isinstance(row, dict), label + '须为对象')
        if v2:
            active = row.get('effect_refs', [])
            context = row.get('context_effect_refs', [])
            refs(active, effects, label + '/effect_refs', empty=True)
            refs(context, effects, label + '/context_effect_refs', empty=True)
            require(bool(active or context), label + '需实际或明确背景依据')
            require(not set(active) & set(context), label + '同一效果不可同时作为实际和背景依据')
            refs(row.get('scenario_refs'), scenes, label + '/scenario_refs')
            witnesses = set()
            for ids, scene_key in ((active, 'scenario_refs'), (context, 'context_scenario_refs')):
                for eid in ids:
                    applicable = set(row['scenario_refs']) & set(effects[eid][scene_key])
                    require(bool(applicable), label + '的效果不属于引用场景或引用类型不符')
                    if baseline in applicable:
                        witnesses.add(eid)
            if needs_baseline:
                require(baseline in row['scenario_refs'] and bool(witnesses),
                        label + '没有基准场景中的实际或明确背景依据')
            return witnesses
        refs(row.get('effect_refs'), effects, label + '/effect_refs')
        refs(row.get('scenario_refs'), scenes, label + '/scenario_refs')
        if needs_baseline:
            require(baseline in row['scenario_refs'], label + '不能用其他场景代替基准评分')
            require(any(baseline in effects[eid]['scenario_refs'] for eid in row['effect_refs']),
                    label + '没有基准场景中实际讨论过的效果')
        for eid in row['effect_refs']:
            require(set(row['scenario_refs']) & set(effects[eid]['scenario_refs']), label + '的效果不属于引用场景')

    resolved = copy.deepcopy(matchup)
    scores = {}
    for side in ('blue', 'red'):
        team = resolved[side]
        require('counter_links' not in team and 'counter' not in team.get('dimensions', {}),
                side + '克制图和克制分由效果记录生成，不可另填一份')
        require(side in raw, side + '须明确三项评级或null待评')
        ratings = raw[side]
        require(ratings is None or (isinstance(ratings, dict) and set(ratings) == set(COUNTER_WEIGHTS)), side + '需三项净效果评级或null待评')
        parts, evidence = {}, []
        for part, row in (ratings or {}).items():
            evidence_refs(row, side + '/' + part, needs_baseline=True)
            value = row.get('score')
            require(type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 10,
                    side + '/' + part + '须为0–10有效分数')
            if not continuous:
                require(value * 2 == int(value * 2), side + '/' + part + '须为0–10、半分粒度')
            text(row.get('reason'), side + '/' + part + '/reason')
            parts[part] = value
            entry = {'id': side + '-counter-' + part, 'status': 'inference',
                'claim': PART_LABELS[part] + '：' + row['reason'],
                'effect_refs': row.get('effect_refs', []), 'scenario_refs': row['scenario_refs']}
            if v2 and 'context_effect_refs' in row:
                entry['context_effect_refs'] = row['context_effect_refs']
            evidence.append(entry)
        # 各分项评的是同一个五人交互；效果数、目标数、箭头数不作加分项。
        team.setdefault('dimensions', {})
        if ratings is not None:
            team['dimensions']['counter'] = {'parts': parts, 'evidence': evidence}
        team['counter_links'] = [copy.deepcopy(e) for e in effects.values() if e['side'] == side]
        scores[side] = sum(parts[key] * weight for key, weight in COUNTER_WEIGHTS.items()) if ratings is not None else None
        for key, dimension in team['dimensions'].items():
            if key in ('counter', 'strength'):
                continue
            require(isinstance(dimension, dict) and bool(dimension.get('evidence')), side + '/' + key + '缺依据')
            for entry in dimension['evidence']:
                evidence_refs(entry, side + '/' + key)
        for hero, row in realization[side].items():
            if row['percent'] is None:
                continue
            baseline_witnesses = evidence_refs(row, side + '/' + hero, needs_baseline=True)
            candidates = baseline_witnesses if v2 else row['effect_refs']
            relevant = any(hero in effects[eid]['actors' if effects[eid]['side'] == side else 'targets']
                           for eid in candidates)
            require(relevant, side + '/' + hero + '引用的效果没有涉及该英雄')

    direction = ('unresolved' if None in scores.values() else
                 'close' if v2 and math.isclose(scores['blue'], scores['red'], rel_tol=0, abs_tol=1e-10) else
                 'blue' if scores['blue'] > scores['red'] else 'red' if scores['red'] > scores['blue'] else 'close')
    audit = copy.deepcopy(raw)
    audit.update(effects=list(effects.values()), scores_0_10=scores,
                 shared_state=scenes[baseline]['shared_state'], part_weights=COUNTER_WEIGHTS,
                 direction=direction,
                 structure_checked=True, calibrated=False,
                 check_limits='只验证引用、英雄方向、显式资源分配和算数一致；不证明机制、净效果评级或发挥率已实战校准。')
    return resolved, audit
