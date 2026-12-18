"""从均势时点向后估计整局结果，分时评分与赛前综合评分独立。"""
import math

from gap_calibration import gap_probability, display_percentage


VERSION = 'even-state-v1'
WINDOWS = (
    ('early', '前期', 0, 12, 6),
    ('mid', '中期', 12, 18, 12),
    ('late', '后期', 18, None, 18),
)
SIDES = ('blue', 'red')


def fields(value, allowed, where):
    if not isinstance(value, dict):
        raise ValueError(f'{where} 须为对象')
    extra = value.keys() - set(allowed)
    if extra:
        raise ValueError(f'{where} 不支持字段 {sorted(extra)}')
    return value


def note(value, where):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{where} 需要具体说明')
    return value.strip()


def grade(value, where):
    if value is not None and (type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 10):
        raise ValueError(f'{where} 需要 0–10 的有限分数')
    return value


def rate_window(raw, comparison, caps, judgment_weights):
    if raw is None:
        return {'status':'pending', 'reason':'缺少这个时点的双方评级。'}
    fields(raw, {'state','swing','indicators','judgment','pending_reason'}, '时点评估')
    if 'pending_reason' in raw:
        if len(raw) != 1:
            raise ValueError('待评原因与完整时点评分不能同时填写')
        return {'status':'pending', 'reason':note(raw['pending_reason'],'待评原因')}

    # 同一路英雄的年总基础来自实际统计，时点只改变本局战术部分。
    indicators = {'strength':{'cap':caps['strength'], 'reason':'沿用五位英雄同届年总实际分路的基础均分。',
                              **{s:comparison[s]['scores_0_10']['strength'] for s in SIDES}}}
    source = fields(raw.get('indicators',{}), caps.keys()-{'strength'}, '时点指标')
    missing = []
    for key, cap in caps.items():
        if key != 'strength':
            row = fields(source.get(key,{}), {*SIDES,'reason'}, key)
            indicators[key] = {'cap':cap, 'reason':note(row['reason'],key) if 'reason' in row else None,
                               **{s:grade(row.get(s),f'{key}/{s}') for s in SIDES}}
        item = indicators[key]
        if not item['reason'] or any(item[s] is None for s in SIDES):
            missing.append(comparison['dimension_labels'][key])

    judgments = {}
    source = fields(raw.get('judgment',{}), SIDES, '时点主观推演')
    for side in SIDES:
        row = fields(source.get(side,{}), {*judgment_weights, 'plan', 'after_reply'}, side)
        judgments[side] = {k:grade(row.get(k),f'{side}/{k}') for k in judgment_weights}
        judgments[side].update({k:note(row[k],k) if k in row else None for k in ('plan','after_reply')})
        if None in judgments[side].values():
            missing.append(('蓝方' if side=='blue' else '红方')+'获胜路线与对手回应')
    context = {}
    for key,label in (('state','均势起点'),('swing','反转条件')):
        if key in raw:
            context[key] = note(raw[key],label)
        else:
            missing.append(label)
    if missing:
        return {'status':'pending', 'reason':'缺少完整依据：'+'、'.join(missing)+'。'}

    result = dict(status='estimated', **context, indicators=indicators, judgment=judgments)
    for side in SIDES:
        indicator_points = sum(r[side] * r['cap'] / 10 for r in indicators.values())
        judgment_points = 3 * sum(judgments[side][k] * weight for k, weight in judgment_weights.items())
        result[side] = dict(indicator_points=indicator_points, judgment_points=judgment_points,
                            total=indicator_points+judgment_points)
    blue = 100 * gap_probability(result['blue']['total'],result['red']['total'],0)
    shown = display_percentage(blue)
    result.update(blue_percent_unrounded=blue, red_percent_unrounded=100-blue,
                  blue_percent=shown, red_percent=round(100-shown,2))
    return result


def build_phase_outlook(raw, comparison, indicator_caps, judgment_weights):
    fields(raw, {'version','windows'}, 'phase_outlook')
    if raw.get('version') != VERSION:
        raise ValueError('未知的 phase_outlook 版本')
    inputs = fields(raw.get('windows'), [w[0] for w in WINDOWS], 'windows')
    windows = []
    for key,label,start,end,anchor in WINDOWS:
        value = rate_window(inputs.get(key), comparison, indicator_caps, judgment_weights)
        windows.append(dict(key=key,label=label,start_minute=start,end_minute=end,anchor_minute=anchor,**value))
    return dict(version=VERSION,target='final_game_win',baseline='even_state',calibrated=False,
                weights={'indicators':.7,'judgment':.3},judgment_weights=dict(judgment_weights), windows=windows)
