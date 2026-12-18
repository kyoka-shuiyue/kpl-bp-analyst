#!/usr/bin/env python3
"""年总阵容评分：指标70（六维55＋补充15）＋主观推演30，统一换算胜率估计。"""
import argparse
import copy
import json
import math
from pathlib import Path
from mechanism_strength import FACTOR_KEYS, mechanism_strength, validate_weights
from pure_hero_strength import pure_strength
from annual_coach_strength import VERSION_COACH, matchup_ratings
from aggregate_games import hero_family
from team_counter import COUNTER_WEIGHTS, resolve_team_counter
from gap_calibration import MODEL as GAP_MODEL, display_percentage, gap_probability, iso_date, resolve_gap_profile
from phase_outlook import build_phase_outlook
from gap_release import read_release

VERSION = 'kpl-bp-v4-20261030'
VERSION_V4 = VERSION
VERSION_V5 = 'kpl-bp-v5-20261031'
VERSION_PURE = 'kpl-bp-pure-v1-20261106'
RADAR = {'strength':15, 'counter':14, 'synergy':9, 'structure':8, 'engage':5, 'sidelane':4}
SUPPLEMENT = {'objectives':6, 'lane_jungle':4, 'timing':3, 'recovery':2}
SIMULATION = {'opening':8, 'first_fight':10, 'mid_late':8, 'adaptation':4}
CAPS = {**RADAR, **SUPPLEMENT, **SIMULATION}
LABELS = dict(zip(CAPS, ['阵容强度','克制关系','阵容联动','攻防结构','开团能力','带线能力',
                       '资源控制与推进','线权与野区','强势窗口','失误恢复',
                       '开局推演','第一轮关键团','中后期推演','反制与调整']))
PARTS = {
 'strength':{'role_strength':1},
 'counter':COUNTER_WEIGHTS,
 'synergy':{'sequence':.65,'economy':.35},
 'structure':{'frontline':.3,'damage_coverage':.4,'core_safety':.3},
 'engage':{'access':.45,'reliability':.35,'options':.20},
 'sidelane':{'clear':.3,'duel_safety':.4,'rotation':.3},
 'objectives':{'neutral':.4,'tower':.4,'siege':.2},
 'lane_jungle':{'lanes':.5,'jungle':.3,'first_rotation':.2},
 'timing':{'coverage':.6,'cooldowns':.4},
 'recovery':{'miss_open':.35,'missing_flash':.25,'late_ally':.2,'behind':.2},
 'opening':{'feasible':.6,'response':.4},
 'first_fight':{'feasible':.6,'response':.4},
 'mid_late':{'feasible':.6,'response':.4},
 'adaptation':{'branch':.6,'fallback':.4}}
ROLES = {'对抗路','打野','中路','发育路','游走'}
OPERATIONS_MODEL = 'operations-v1'
LEGACY_SIDELANE_MODEL = 'sidelane-v1'
OPERATIONS_PARTS = {'wave_management':.25, 'rotation_coordination':.20,
                    'vision_control':.20, 'map_pressure':.20, 'resource_trade':.15}
OPERATIONS_NOTE = ('评估相近执行水平下阵容提供的中后期地图调度条件：兵线管理25%、转线协同20%、'
                   '视野信息20%、地图牵制20%、资源交换15%。每项0–10分，加权后贡献上限仍为4分。'
                   '开局线野另评开局优势；目标与推进另评到位后的拿龙拆塔效率；主观推演另评具体行动与退路。')


def require(ok, message):
    if not ok: raise ValueError(message)


def finite(x):
    return isinstance(x, (int,float)) and not isinstance(x,bool) and math.isfinite(x)


def text_ok(x, length=12):
    return isinstance(x,str) and len(x.strip()) >= length


def synergy_level(score):
    require(finite(score) and 0<=score<=10, '联动分须在0–10')
    return '强' if score>=7 else '中' if score>=4 else '弱'


def fallback_required(kpl_role_games):
    require(kpl_role_games is None or (type(kpl_role_games) is int and kpl_role_games>=0), '同位置场次须为非负整数或null')
    return kpl_role_games is None or kpl_role_games<5


def round_probability(p):
    # 先围绕50舍入偏离量，保持交换双方严格互补。
    d=p-50
    return 50 if abs(d)<1e-10 else int(50+math.copysign(math.floor(abs(d)+.5+1e-10),d))


def build_score_prediction(comparison, *, model=None, profile=None, as_of=None):
    """仅从下方同一评分表计算；缺项不填0、不用相似BP替代。"""
    require(model in (None, 'indicator70-judgment30-v1', GAP_MODEL), '未知prediction_model')
    require(model == GAP_MODEL or profile is None and as_of is None,
            'profile与prediction_as_of需显式启用outcome-gap-v1')
    prediction = {
        'method': 'indicator70-judgment30-v1', 'calibrated': False,
        'weights': {'indicators': .70, 'judgment': .30},
        'formula': '总分=六维55+战术补充15+主观推演30；蓝方胜率估计=蓝方总分/(蓝方总分+红方总分)',
        'limits': '按相对总分换算的模型估计，未做实战胜率校准；指标也含机制评级，不等于70%都是客观统计。',
        'status': 'pending', 'favored_side': None,
        'blue_percent': None, 'red_percent': None,
        'blue_percent_unrounded': None, 'red_percent_unrounded': None,
    }
    if model == GAP_MODEL:
        profile, release_reason = read_release(profile, as_of)
        audit = resolve_gap_profile(profile, as_of=as_of)
        if release_reason:
            audit['reason'] = release_reason
        reason_labels = {
            'release_not_yet_available': '本局时点尚不能采用这批独立检验的结论',
            'independent_gate_not_met': '独立系列检验未同时改善方向命中与概率误差',
            'independent_scale_not_supported': '固定原分的独立检验未达到系列数或概率误差改善条件',
            'eligible_independent_scale': '同一份原分经开发与较晚独立系列检验，拉开胜率后的平均平方误差更低',
            'no_profile': '没有开发样本参数', 'unknown_prediction_date': '预测日期未知',
            'profile_not_strictly_before_prediction': '参数开发时点不早于本局预测日期',
            'insufficient_development_series': '开发系列不足4个',
            'nonpositive_fitted_slope': '完整开发样本未拟合出正斜率',
            'series_holdout_brier_not_improved': '留一系列外推Brier未严格优于原比例',
            'eligible_development_fit': '开发样本留一系列外推Brier严格改善且参数时点适用'}
        audit['reason_text'] = reason_labels[audit['reason']]
        prediction.update(method=GAP_MODEL, calibration=audit, display_decimals=2,
                          conversion_label='开发样本换算' if audit['applied'] else '原比例',
                          formula=('总分=六维55+战术补充15+主观推演30；'
                                   'p蓝=logistic(log(T蓝/T红)+k×(T蓝−T红))；k=0时为原比例'),
                          limits=('开发样本换算，未证实长期准确性；' if audit['applied'] else
                                  '原比例：'+audit['reason_text']+'；未做实战胜率校准；') +
                                 '指标也含机制评级，不等于70%都是客观统计。')
    for side in ('blue', 'red'):
        team = comparison[side]
        points = team.get('points', {})
        for key, cap in CAPS.items():
            value = points.get(key)
            require(value is None or (finite(value) and 0 <= value <= cap + 1e-8),
                    f'{side}/{key}:预测贡献分越界或不是有限数')
        row = {'missing_dimensions': [k for k in CAPS if points.get(k) is None]}
        for name, keys in (('radar_points', RADAR), ('supplement_points', SUPPLEMENT), ('judgment_points', SIMULATION)):
            row[name] = sum(points[k] for k in keys) if all(points.get(k) is not None for k in keys) else None
        row['indicator_points'] = (row['radar_points'] + row['supplement_points']
                                   if row['radar_points'] is not None and row['supplement_points'] is not None else None)
        row['total'] = sum(points[k] for k in CAPS) if not row['missing_dimensions'] else None
        for source, target in (('radar_total','radar_points'), ('supplement_total','supplement_points'),
                               ('simulation_total','judgment_points'), ('objective_total','indicator_points'), ('total','total')):
            if source in team:
                require(finite(team[source]) and row[target] is not None and
                        math.isclose(team[source], row[target], rel_tol=0, abs_tol=1e-8),
                        f'{side}:预测与中央{source}必须来自同一分项')
        prediction[side] = row
    if any(prediction[s]['total'] is None for s in ('blue', 'red')):
        prediction['reason'] = '双方完整的70分指标和30分主观推演尚未齐全，保留已知分项，综合胜率待评。'
        return prediction
    blue, red = (prediction[s]['total'] for s in ('blue', 'red'))
    if model == GAP_MODEL:
        prediction['baseline_blue_percent_unrounded'] = 100*gap_probability(blue, red, 0)
        prediction['baseline_red_percent_unrounded'] = 100-prediction['baseline_blue_percent_unrounded']
        prediction['score_difference_blue_minus_red'] = blue-red
    probability = (100 * gap_probability(blue, red, prediction['calibration']['k']) if model == GAP_MODEL
                   else 100 * blue / (blue + red) if blue + red else 50.0)
    if model == GAP_MODEL:
        shown = display_percentage(probability)
    else:
        shown = round_probability(probability)
    prediction.update(status='estimated', blue_percent=shown, red_percent=100-shown,
                      blue_percent_unrounded=probability, red_percent_unrounded=100-probability,
                      favored_side='even' if math.isclose(blue,red,rel_tol=0,abs_tol=1e-8) else 'blue' if blue>red else 'red',
                      reason='使用下方完整总分，70/30已包含在分项上限中，不再重复乘权重。')
    if model == GAP_MODEL:
        # 消除单项净优势，其他项不动。只提示原判断依赖哪些评分，不替换预测。
        margin = blue - red
        sensitive = []
        if abs(margin) > 1e-8:
            for key in CAPS:
                delta = comparison['blue']['points'][key] - comparison['red']['points'][key]
                left = margin - delta
                if abs(left) <= 1e-8 or margin * left < 0:
                    sensitive.append(dict(key=key, remaining_gap=left,
                                          outcome='even' if abs(left) <= 1e-8 else 'reversed'))
        prediction['sensitive_dimensions'] = sensitive
    return prediction


def prediction_date(matchup, ratings):
    """用真实比赛日检查适用性；不以统计截止日或电脑今天冒充比赛日。"""
    presentation = matchup.get('presentation', {})
    dates = [value for value in (ratings.get('before_game_date'), matchup.get('date'),
             presentation.get('match_date'), presentation.get('date')) if value is not None]
    for value in dates:
        iso_date(value, '比赛日期')
    require(len(set(dates)) <= 1, '真实比赛日期字段冲突')
    actual = dates[0] if dates else matchup.get('before_date')
    explicit = matchup.get('prediction_as_of')
    if explicit is not None:
        iso_date(explicit, 'prediction_as_of')
        require(actual is None or explicit == actual, 'prediction_as_of不可改写真实比赛日')
    return actual or explicit


def validate_profiles(team, side, formula_version=VERSION_V4):
    roles=team.get('roles',{})
    require(set(roles)==ROLES and all(isinstance(h,str) and h.strip() for h in roles.values()) and len({hero_family(h) for h in roles.values()})==5,
            f'{side}:需五位置主方案且英雄唯一')
    profiles=team.get('hero_profiles',{})
    require(set(profiles)==set(roles.values()), f'{side}:需全部五英雄强度、输出、承伤档案')
    for role,hero in roles.items():
        p=profiles[hero]
        require(isinstance(p,dict),f'{hero}:英雄档案须为对象')
        require(p.get('role')==role,f'{hero}:档案位置与主方案不符')
        if formula_version==VERSION_PURE:
            pure_strength(p)
        else:
            for key in ['strength','damage','tanking']:
                require(finite(p.get(key)) and 0<=p[key]<=10,f'{hero}/{key}:需0–10有限分')
        if formula_version==VERSION_PURE:
            continue
        elif formula_version==VERSION_V5:
            require(p.get('rating_basis')=='analyst',f'{hero}:v5评分性质须为analyst')
            require(p.get('strength_source')=='mechanism_baseline',f'{hero}:v5强度来源须为机制基线')
            factors=p.get('mechanism_factors')
            require(isinstance(factors,dict) and set(factors)==FACTOR_KEYS,f'{hero}:mechanism_factors须含完整四因子')
            evidence=p.get('mechanism_evidence')
            require(isinstance(evidence,dict) and set(evidence)==FACTOR_KEYS,f'{hero}:mechanism_evidence须含完整四因子依据')
            for key in FACTOR_KEYS:
                require(text_ok(evidence.get(key)),f'{hero}/mechanism_evidence/{key}:依据至少12字')
            if 'mechanism_weights' in p:
                try: validate_weights(p['mechanism_weights'])
                except ValueError as exc: raise ValueError(f'{hero}: {exc}') from exc
            expected=mechanism_strength(factors)
            require(math.isclose(p['strength'],expected,rel_tol=0,abs_tol=1e-8),
                    f'{hero}:strength须等于v5四因子机制公式结果')
            scope=p.get('scope_notes')
            require(text_ok(scope,24) and role in scope and any(token in scope.lower() for token in ['版本','补丁','patch']),
                    f'{hero}:scope_notes须具体说明职责与版本限制')
            if 'capability_evidence' in p:
                require(text_ok(p.get('capability_evidence')),f'{hero}/capability_evidence:需具体依据')
            if 'strength_evidence' in p:
                require(text_ok(p.get('strength_evidence')),f'{hero}/strength_evidence:需具体依据')
            if fallback_required(p.get('kpl_role_games')):
                require(p.get('peak_lookup') in ['retrieved','unavailable'],f'{hero}:同位置少于5场或未知，需补查巅峰前1000并标状态')
                require(text_ok(p.get('peak_note')),f'{hero}:需说明补查结果或缺口，不能将未知当0')
        else:
            require(p.get('rating_basis') in ['statistical','analyst','neutral_assumption'], f'{hero}:需标评分性质')
            for key in ['strength_evidence','capability_evidence']:
                require(text_ok(p.get(key)), f'{hero}/{key}:需具体依据')
            require(text_ok(p.get('data_scope')),f'{hero}:需数据环境、日期与版本限制')
            if fallback_required(p.get('kpl_role_games')):
                require(p.get('peak_lookup') in ['retrieved','unavailable'],f'{hero}:同位置少于5场或未知，需补查巅峰前1000并标状态')
                require(text_ok(p.get('peak_note')), f'{hero}:需说明补查结果或缺口，不能将未知当0')
            require(p.get('strength_source') in ['kpl_role','peak1000_reference','mechanism_assumption'], f'{hero}:需分清职业、千强与机制评分')
            if p['strength_source']=='kpl_role':
                require(p.get('kpl_role_games') is not None and p['kpl_role_games']>=5,f'{hero}:职业主样本至少5场')
            if p['strength_source']=='peak1000_reference':
                require(p.get('peak_lookup')=='retrieved',f'{hero}:未取得千强资料，不能标千强评分')
    return roles, profiles


def validate_counter_links(links, own_heroes, opposing_heroes, side):
    require(isinstance(links,list),f'{side}:克制关系须为列表；未发现实质关系时允许空列表')
    own, opposing=set(own_heroes),set(opposing_heroes)
    seen_ids=set();seen_relations=set();validated=[]
    for link in links:
        require(isinstance(link,dict),f'{side}:counter_link须为对象')
        identifier=link.get('id')
        require(isinstance(identifier,str) and identifier.strip() and identifier not in seen_ids,
                f'{side}:counter_link id缺失或重复')
        seen_ids.add(identifier)
        actors,targets=link.get('actors'),link.get('targets')
        require(isinstance(actors,list) and actors and all(isinstance(h,str) for h in actors)
                and len(set(actors))==len(actors) and set(actors)<=own,
                f'{side}/{identifier}:actors须为不重复的己方英雄')
        require(isinstance(targets,list) and targets and all(isinstance(h,str) for h in targets)
                and len(set(targets))==len(targets) and set(targets)<=opposing,
                f'{side}/{identifier}:targets须为不重复的对方英雄')
        relation=(tuple(sorted(actors)),tuple(sorted(targets)))
        require(relation not in seen_relations,f'{side}:重复的counter_link关系')
        seen_relations.add(relation)
        score=link.get('score')
        level=synergy_level(score)
        require(link.get('level')==level,f'{side}/{identifier}:克制等级与分数不符')
        for field in ('mechanism','condition','response'):
            require(text_ok(link.get(field)),f'{side}/{identifier}/{field}:需具体说明')
        validated.append(copy.deepcopy(link))
    return validated


def is_annual_input(matchup):
    version = matchup.get('formula_version')
    return version is None or version == VERSION_COACH or (version == 'kpl-bp-v6-20261031' and 'statistics_snapshot' not in matchup)


def annual_dimension_config(matchup):
    """保留旧sidelane接口；新版显式启用五项运营，禁止双方混口径。"""
    models = set()
    for side in ('blue', 'red'):
        supplied = matchup.get(side, {}).get('dimensions', {})
        require(isinstance(supplied, dict), f'{side}:dimensions须为对象')
        dim = supplied.get('sidelane')
        if dim is None:
            continue
        require(isinstance(dim, dict), f'{side}/sidelane:维度须为对象')
        model = dim.get('model', LEGACY_SIDELANE_MODEL)
        require(model in (OPERATIONS_MODEL, LEGACY_SIDELANE_MODEL), f'{side}/sidelane:未知运营模型')
        models.add(model)
    require(len(models) <= 1, '双方运营维度不可混用五项运营与旧带线口径')
    model = next(iter(models), OPERATIONS_MODEL)
    weights = copy.deepcopy(PARTS)
    labels = {**LABELS, 'sidelane':'运营能力' if model == OPERATIONS_MODEL else '带线能力（旧口径）'}
    if model == OPERATIONS_MODEL:
        weights['sidelane'] = OPERATIONS_PARTS.copy()
    note = (OPERATIONS_NOTE if model == OPERATIONS_MODEL else
            '沿用旧版清线30%、单线安全40%、转线30%；尚未按五项综合运营重评，不将旧分改称运营分。')
    return dict(dimension_models={'sidelane':model}, dimension_labels=labels,
                dimension_part_weights=weights, dimension_notes={'sidelane':note})


def annual_compare(matchup, skill_dir=None):
    """当前入口只使用年总实际分路统计；缺项保持未知，不生成半套总分。"""
    from rating_frame import resolve_frame
    frame = resolve_frame(matchup)
    matchup, team_counter = resolve_team_counter(matchup)
    if matchup.get('prediction_model') == GAP_MODEL:
        from payoff_review import validate_payoff_reviews
        validate_payoff_reviews(matchup)
    dimension_config = annual_dimension_config(matchup)
    ratings = matchup_ratings(matchup, skill_dir)
    from report_provenance import annual_context
    context = annual_context(matchup, ratings, skill_dir)
    require(matchup.get('mode') in ('draft', 'ultimate'), '需明确普通征召或巅峰对决')
    result = {**{k:ratings[k] for k in ('source_snapshot_id','source_cutoff','before_date','before_game','before_game_date','before_game_number','before_game_series_id','effective_scope','scope_id') if k in ratings},
              'formula_version': VERSION_COACH, 'calibrated': False,
              'radar_caps': RADAR, 'supplement_caps': SUPPLEMENT, 'simulation_caps': SIMULATION,
              'snapshot_id': ratings['snapshot_id'], 'data_cutoff': ratings['cutoff'],
              'sources': copy.deepcopy(context['sources']), 'score_status': 'annual_statistics_partial',
              **dimension_config}
    if team_counter is not None:
        result['team_counter'] = team_counter
    picks = []
    for side in ('blue', 'red'):
        team = matchup.get(side, {})
        roles = team.get('roles', {})
        require(isinstance(roles, dict) and set(roles) == ROLES and
                all(isinstance(h, str) and h.strip() for h in roles.values()) and len(set(roles.values())) == 5,
                f'{side}:需五位置及唯一有效英雄')
        picks.extend(roles.values())
        enemy_roles = matchup.get('red' if side == 'blue' else 'blue', {}).get('roles', {})
        for kind in ('counter_links', 'synergy_links'):
            links = team.get(kind, [])
            require(isinstance(links, list), f'{side}/{kind}:须为列表')
            for link in links:
                require(isinstance(link, dict), f'{side}/{kind}:关系须为对象')
                own = link.get('actors') if kind == 'counter_links' else link.get('heroes')
                require(isinstance(own, list) and own and len(own) == len(set(own)) and
                        set(own) <= set(roles.values()), f'{side}/{kind}:己方英雄无效')
                if kind == 'counter_links':
                    targets = link.get('targets')
                    require(isinstance(targets, list) and targets and set(targets) <= set(enemy_roles.values()),
                            f'{side}/{kind}:对方英雄无效')
                    fields = ('mechanism', 'condition', 'response')
                else:
                    require(2 <= len(own) <= 5, f'{side}/{kind}:联动需2–5名英雄')
                    fields = ('chain', 'counterplay')
                require(all(isinstance(link.get(k), str) and link[k].strip() for k in fields),
                        f'{side}/{kind}:缺少机制或条件依据')
        profiles = {h: {'role': role, 'strength': context['heroes'][side][h].get('score'),
                        'strength_source': 'annual_coach_statistics',
                        'annual_statistics': copy.deepcopy(context['heroes'][side][h]),
                        'data_scope': ratings.get('scope_id',ratings['snapshot_id'])} for role, h in roles.items()}
        values = [p['strength'] for p in profiles.values()]
        base = sum(values) / 5 if all(finite(v) for v in values) else None
        supplied = team.get('dimensions', {})
        require(isinstance(supplied, dict), f'{side}:dimensions须为对象')
        dimensions = {}; scores = {}; points = {}; seen = set()
        for key, cap in CAPS.items():
            if key == 'strength':
                scores[key] = base; points[key] = base * cap / 10 if base is not None else None
                dimensions[key] = {'parts': {'role_strength': base}, 'evidence': [{
                    'id': side + '-annual-strength', 'status': 'verified',
                    'claim': '基础轴由选定年总快照的五位实际分路英雄分均值自动计算；缺分时保持待核。'}]}
                continue
            dim = supplied.get(key)
            if dim is None:
                scores[key] = points[key] = None
                continue
            require(isinstance(dim, dict), f'{side}/{key}:维度须为对象')
            parts = dim.get('parts', {})
            weights = dimension_config['dimension_part_weights'][key]
            require(isinstance(parts, dict) and set(parts) == set(weights) and all(finite(v) and 0 <= v <= 10 for v in parts.values()),
                    f'{side}/{key}:需完整且有效的0–10子项')
            evidence = dim.get('evidence')
            require(isinstance(evidence, list) and evidence, f'{side}/{key}:缺依据')
            for item in evidence:
                require(isinstance(item, dict), f'{side}/{key}:依据须为对象')
                eid = item.get('id')
                require(isinstance(eid, str) and eid.strip() and eid not in seen and text_ok(item.get('claim')) and
                        item.get('status') in ('verified', 'inference', 'conditional'), f'{side}/{key}:依据无效或重复')
                seen.add(eid)
            if key == 'sidelane' and dimension_config['dimension_models'][key] == OPERATIONS_MODEL:
                evidence_parts = [item.get('part') for item in evidence]
                require(all(isinstance(p, str) for p in evidence_parts) and
                        len(evidence_parts) == len(weights) and set(evidence_parts) == set(weights),
                        f'{side}/sidelane:五项运营各需一条独立part依据')
            if key in SIMULATION:
                scene = dim.get('scenario', {})
                require(all(text_ok(scene.get(k)) for k in ('trigger','own_action','opponent_response','interaction','failure'))
                        and scene.get('incremental') is True, f'{side}/{key}:推演需完整条件及增量标记')
            dimensions[key] = copy.deepcopy(dim)
            scores[key] = sum(parts[p] * w for p, w in weights.items())
            points[key] = scores[key] * cap / 10
        complete = all(finite(v) for v in points.values())
        result[side] = {'roles': copy.deepcopy(roles), 'hero_profiles': profiles, 'dimensions': dimensions,
                        'scores_0_10': scores, 'points': points,
                        'radar_scores_0_10': {k: scores[k] for k in RADAR},
                        'counter_links': copy.deepcopy(team.get('counter_links', [])),
                        'synergy_links': copy.deepcopy(team.get('synergy_links', [])),
                        'strength_points': points['strength'], 'missing_dimensions': [k for k,v in points.items() if v is None]}
        if complete:
            totals = {name: sum(points[k] for k in keys) for name,keys in
                      (('radar_total',RADAR),('supplement_total',SUPPLEMENT),('simulation_total',SIMULATION))}
            result[side].update(totals, objective_total=totals['radar_total']+totals['supplement_total'],
                                total=sum(points.values()))
    require(len(set(picks)) == 10 or matchup['mode'] == 'ultimate', '普通征召不可跨队镜像')
    if all('total' in result[s] for s in ('blue', 'red')):
        result['score_status'] = 'annual_statistics_with_analyst_dimensions_unvalidated'
    if frame is not None:
        result['rating_frame'] = frame
    if 'effect_review' in matchup:
        from effect_review import validate_review
        result['effect_review'] = validate_review(matchup, result)
    model = matchup.get('prediction_model')
    profile = None
    if model == GAP_MODEL:
        profile_path = (Path(skill_dir) if skill_dir else Path(__file__).resolve().parents[1]) / 'references/prediction-gap-profile.json'
        if profile_path.exists():
            profile = json.loads(profile_path.read_text(encoding='utf8'))
    result['score_prediction'] = build_score_prediction(result, model=model, profile=profile,
                              as_of=prediction_date(matchup, ratings) if model == GAP_MODEL else None)
    result['prediction_scope'] = {
        'label': '双方执行水平相当',
        'detail': '假定双方选手的操作、英雄熟练度和团队配合处于相当的职业水平。'
                  '苛刻的进场时机、多人跟进的难度仍计入阵容评分。个人专精、临场状态和具体战队的实力差另行分析。'
    }
    if 'phase_outlook' in matchup:
        result['phase_outlook'] = build_phase_outlook(matchup['phase_outlook'], result, {**RADAR, **SUPPLEMENT}, PARTS['mid_late'])
    return result


def compare(matchup, skill_dir=None):
    if 'phase_outlook' in matchup:
        require(is_annual_input(matchup), '分时段估计需要同届年总分路基础')
    if 'effect_review' in matchup:
        require(is_annual_input(matchup), '共用收益核对仅用于年总阵容入口')
    if 'rating_frame' in matchup:
        require(is_annual_input(matchup), 'rating_frame 仅用于年总阵容入口')
    require(matchup.get('team_counter') is None or is_annual_input(matchup), '五人克制评估仅用于年总入口')
    if 'before_game' in matchup:
        require(matchup['before_game'] is not None, 'before_game不可为null')
    if 'before_date' in matchup or 'before_game' in matchup:
        require(is_annual_input(matchup), '旧人工公式不支持赛前时点，请使用年总统计入口')
        require('before_date' not in matchup or matchup['before_date'] is not None, 'before_date不可为null')
    if is_annual_input(matchup):
        return annual_compare(matchup, skill_dir)
    # 历史入口也先核验固定快照，未知ID不能绕过渲染入口直接计分。
    if matchup.get('statistics_snapshot') is not None:
        from report_provenance import build_context
        build_context(matchup, skill_dir)
    if matchup.get('formula_version') == 'kpl-bp-v6-20261031':
        from report_provenance import build_context
        from assessment_review import review_assessment
        build_context(matchup, skill_dir)
        require(review_assessment(matchup) is not None, '历史v6需共同场景assessment')
        return {'formula_version': matchup['formula_version'], 'calibrated': False, 'score_status': 'not_scored',
                **{s: {k: copy.deepcopy(matchup[s].get(k, {} if k in ('roles','hero_profiles') else []))
                       for k in ('roles','hero_profiles','counter_links','synergy_links')} for s in ('blue','red')}}
    formula_version=matchup.get('formula_version')
    require(formula_version in [VERSION_V4,VERSION_V5,VERSION_PURE], '需要v4、v5或pure输入；历史九维分不可直接冒充六维分')
    require(matchup.get('mode') in ['draft','ultimate'], '需明确普通征召或巅峰对决')
    result={'formula_version':formula_version,'calibrated':False,'radar_caps':RADAR,
            'supplement_caps':SUPPLEMENT,'simulation_caps':SIMULATION,
            'probability_kind':'历史总分比值，仅保留接口兼容；不是胜率、置信度或优势大小'}
    v5_counter_links={}
    if formula_version in (VERSION_V5,VERSION_PURE):
        for side,opponent in [('blue','red'),('red','blue')]:
            team=matchup.get(side,{})
            enemy=matchup.get(opponent,{})
            own_roles=team.get('roles',{}) if isinstance(team,dict) else {}
            enemy_roles=enemy.get('roles',{}) if isinstance(enemy,dict) else {}
            require(isinstance(own_roles,dict) and isinstance(enemy_roles,dict),f'{side}:缺少对阵位置')
            require(set(own_roles)==ROLES and all(isinstance(h,str) and h.strip() for h in own_roles.values())
                    and len({hero_family(h) for h in own_roles.values()})==5,f'{side}:需五个有效且唯一的位置英雄')
            require(set(enemy_roles)==ROLES and all(isinstance(h,str) and h.strip() for h in enemy_roles.values())
                    and len({hero_family(h) for h in enemy_roles.values()})==5,f'{opponent}:需五个有效且唯一的位置英雄')
            v5_counter_links[side]=validate_counter_links(team.get('counter_links'),own_roles.values(),enemy_roles.values(),side)
    picks=[]
    for side in ['blue','red']:
        team=matchup.get(side,{})
        roles,profiles=validate_profiles(team,side,formula_version); picks.extend(roles.values())
        dimensions=team.get('dimensions',{})
        require(set(dimensions)==set(CAPS),f'{side}:需六维、补充四项与推演四阶段，不能静默填0')
        seen=set(); scores={}; points={}
        for key,cap in CAPS.items():
            dim=dimensions[key];parts=dim.get('parts',{})
            require(set(parts)==set(PARTS[key]),f'{side}/{key}:子项缺失或多余')
            require(all(finite(v) and 0<=v<=10 for v in parts.values()),f'{side}/{key}:子分须在0–10')
            ev=dim.get('evidence')
            require(isinstance(ev,list) and ev,f'{side}/{key}:缺依据')
            for e in ev:
                eid=e.get('id')
                require(isinstance(eid,str) and eid.strip() and eid not in seen,f'{side}:同一效果不能跨项重复计分')
                require(text_ok(e.get('claim')) and e.get('status') in ['verified','inference','conditional'],f'{side}/{key}:需具体依据及事实/推断/条件标记')
                seen.add(eid)
            if key in SIMULATION:
                scene=dim.get('scenario',{})
                require(all(text_ok(scene.get(k)) for k in ['trigger','own_action','opponent_response','interaction','failure']),f'{side}/{key}:推演需触发、己方行动、对方应对、技能交互与失效分支')
                require(scene.get('incremental') is True, f'{side}/{key}:推演只评价对局路径的增量，不能重评静态能力')
            scores[key]=sum(parts[p]*w for p,w in PARTS[key].items())
            points[key]=scores[key]*cap/10
        base=sum(p['strength'] for p in profiles.values())/5
        require(math.isclose(scores['strength'],base,abs_tol=1e-8),f'{side}:阵容基础强度须与五位置英雄强度均值一致')
        links=team.get('synergy_links')
        require(isinstance(links,list) and len(links)>=2,f'{side}:至少写两条主要联动和反制')
        for link in links:
            hs=link.get('heroes',[])
            require(2<=len(hs)<=5 and len(set(hs))==len(hs) and set(hs)<=set(roles.values()),f'{side}:联动英雄无效')
            level=synergy_level(link.get('score'))
            require(link.get('level')==level and text_ok(link.get('chain')) and text_ok(link.get('counterplay')),f'{side}:联动需强中弱等级、动作链与反制')
        radar=sum(points[k] for k in RADAR); extra=sum(points[k] for k in SUPPLEMENT); sim=sum(points[k] for k in SIMULATION)
        result[side]={'roles':roles,'hero_profiles':profiles,'radar_scores_0_10':{k:scores[k] for k in RADAR},
                      'scores_0_10':scores,'points':points,'radar_total':radar,'supplement_total':extra,
                      'objective_total':radar+extra,'simulation_total':sim,'total':radar+extra+sim,
                      'synergy_links':links,'counter_links':v5_counter_links.get(side,copy.deepcopy(team.get('counter_links',[]))),
                      'dimensions':dimensions}
    require(len({hero_family(h) for h in picks})==10 or matchup['mode']=='ultimate','普通征召不可跨队镜像')
    blue=result['blue']['total'];red=result['red']['total'];denom=blue+red
    p=100*blue/denom if denom else 50
    shown=round_probability(p)
    result.update(score_difference_blue_minus_red=blue-red,blue_probability_unrounded=p,
                  blue_estimate_percent=shown,red_estimate_percent=100-shown,
                  probability_formula='p蓝=总分蓝/(总分蓝+总分红)；双方均为0时50%；按同一概率取互补整数',
                  probability_limits='历史兼容字段。比值依赖量表零点，不用于v6判断或主图；不是胜率、置信度或优势大小',
                  score_status=('pure_strength_with_legacy_other_dimensions_unvalidated'
                                if formula_version==VERSION_PURE else 'legacy_heuristic_unvalidated'))
    return result


def test_matchup(value=7):
    def team(prefix):
        heroes=[prefix+str(i) for i in range(5)];roles=dict(zip(sorted(ROLES),heroes))
        return {'roles':roles,'hero_profiles':{h:{'role':r,'strength':value,'damage':value,'tanking':value,
                    'rating_basis':'analyst','strength_evidence':'这是测试专用的角色强度假设依据。','capability_evidence':'这是测试专用的输出和承伤假设依据。',
                    'data_scope':'仅供程序边界测试，不代表真实英雄数据。','kpl_role_games':None,'peak_lookup':'unavailable',
                    'peak_note':'测试环境不请求网络，不能生成实际巅峰数据。','strength_source':'mechanism_assumption'} for r,h in roles.items()},
                'dimensions':{k:{'parts':{p:value for p in PARTS[k]},
                    'evidence':[{'id':prefix+k,'claim':'测试场景采用对称条件，避免引入其他差异。','status':'inference'}],
                    **({'scenario':{**{s:'这是用于边界检查的测试场景具体说明。' for s in ['trigger','own_action','opponent_response','interaction','failure']},'incremental':True}} if k in SIMULATION else {})} for k in CAPS},
                'synergy_links':[{'heroes':heroes[:2],'score':7,'level':'强','chain':'测试角色先控制再跟进输出的动作链。','counterplay':'测试对手可以提前退开并等待关键技能。'},
                                 {'heroes':heroes[2:],'score':5,'level':'中','chain':'测试角色共同完成后续站位与资源接应。','counterplay':'测试对手可以用兵线牵制打断同步到场。'}]}
    return {'formula_version':VERSION,'mode':'draft','blue':team('b'),'red':team('r')}


def self_test():
    assert sum(RADAR.values())==55 and sum(SUPPLEMENT.values())==15 and sum(SIMULATION.values())==30
    assert min(RADAR[k] for k in ['strength','counter'])>max(RADAR[k] for k in ['synergy','structure'])
    assert min(RADAR[k] for k in ['synergy','structure'])>RADAR['engage']>RADAR['sidelane']
    assert fallback_required(4) and not fallback_required(5) and fallback_required(None)
    assert [synergy_level(v) for v in [3.9,4,6.9,7]]==['弱','中','中','强']
    for v in [0,7,10]:
        r=compare(test_matchup(v)); assert math.isclose(r['blue']['total'],10*v) and r['blue_estimate_percent']==50
        assert math.isclose(r['blue']['radar_total'],5.5*v)
    paired=test_matchup(7.5);paired['red']=test_matchup(6.5)['red']
    ratio=compare(paired)
    assert math.isclose(ratio['blue_probability_unrounded'],100*75/140) and ratio['blue_estimate_percent']==54
    paired=test_matchup(0);paired['red']=test_matchup(10)['red']
    assert compare(paired)['blue_estimate_percent']==0
    m=test_matchup();a=compare(m)
    m['blue']['dimensions']['first_fight']['parts']['response']=10
    b=compare(m); assert b['blue']['total']>a['blue']['total'] and b['blue_probability_unrounded']>50
    swapped=compare({**m,'blue':m['red'],'red':m['blue']})
    assert math.isclose(b['blue_probability_unrounded']+swapped['blue_probability_unrounded'],100)
    assert b['blue_estimate_percent']+swapped['blue_estimate_percent']==100
    assert b['blue']['radar_scores_0_10']==a['blue']['radar_scores_0_10']
    def reject(change):
        bad=copy.deepcopy(m);change(bad)
        try: compare(bad)
        except ValueError: return
        raise AssertionError('未拒绝无效输入')
    reject(lambda x:x['blue']['dimensions']['engage']['parts'].update(access=float('nan')))
    reject(lambda x:x['blue']['dimensions']['engage']['parts'].update(access=11))
    reject(lambda x:x['blue']['hero_profiles'].pop(next(iter(x['blue']['hero_profiles']))))
    reject(lambda x:next(iter(x['blue']['hero_profiles'].values())).update(kpl_role_games=-1))
    reject(lambda x:next(iter(x['blue']['hero_profiles'].values())).update(peak_lookup=None))
    reject(lambda x:x['blue']['dimensions']['opening'].pop('scenario'))
    reject(lambda x:x['blue']['dimensions']['engage']['evidence'][0].update(id='bstrength'))
    reject(lambda x:x['blue']['dimensions']['strength']['parts'].update(role_strength=9))
    print('PASS：55/15/30、权重次序、4/5阈值、未知样本、十英雄、联动等级、场景完整、数值范围、相对比分互补及雷达隔离')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('input',nargs='?',type=Path);p.add_argument('--output',type=Path);p.add_argument('--self-test',action='store_true');a=p.parse_args()
    if a.self_test: self_test();return
    if not a.input: p.error('需要v4或v5评分JSON')
    result=compare(json.loads(a.input.read_text(encoding='utf8')));out=json.dumps(result,ensure_ascii=False,indent=2)+'\n'
    if a.output: a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(out,encoding='utf8')
    else: print(out)


if __name__=='__main__': main()
