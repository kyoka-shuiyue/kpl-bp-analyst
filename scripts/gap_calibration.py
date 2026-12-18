"""分差换算的独立开发集拟合；输出仅含方法审计元数据，不保存训练行。"""
import hashlib
import json
import math
from datetime import date

MODEL = 'outcome-gap-v1'
SCHEMA = 'gap-profile-v1'
OBJECTIVE = {'series_weighting': 'equal_series_sum_of_mean_log_loss',
             'penalty': '0.5*(k/0.08)^2', 'k_min': 0.0, 'k_max': 0.20,
             'penalty_scale': 0.08, 'solver': 'derivative-bisection-100-v1'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def iso_date(value, label):
    try:
        require(isinstance(value, str) and date.fromisoformat(value).isoformat() == value,
                label + '须为YYYY-MM-DD有效日期')
    except (TypeError, ValueError):
        raise ValueError(label + '须为YYYY-MM-DD有效日期') from None
    return value


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':'), allow_nan=False).encode('utf8')).hexdigest()


def display_percentage(probability):
    """以 50 为中心舍入到两个小数，交换双方保持显示互补。输入单位为百分数。"""
    deviation = probability-50
    units = 5000 if abs(deviation)<1e-10 else 5000 + math.copysign(math.floor(abs(deviation)*100+.5+1e-10), deviation)
    return units/100


def gap_probability(blue, red, k=0.0):
    """返回0–1；零分保持原比例边界，斜率非负故不会反转方向。"""
    require(all(finite(v) and 0 <= v <= 100 + 1e-8 for v in (blue, red)), '两队总分须在0–100')
    require(finite(k) and 0 <= k <= OBJECTIVE['k_max'], 'k须在0–0.20')
    if blue + red == 0:
        return 0.5
    if k == 0 or blue == 0 or red == 0:
        return blue / (blue + red)
    z = math.log(blue / red) + k * (blue - red)
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1 + ez)


def validated_records(records, dataset_role):
    require(dataset_role in ('development', 'holdout'), '未知分组')
    require(isinstance(records, list), '比赛记录须为列表')
    result, seen = [], set()
    fields = {'game_id', 'series_id', 'blue_total', 'red_total', 'blue_won'}
    for row in records:
        require(isinstance(row, dict) and fields <= set(row) <= fields | {'split'},
                '比赛行仅允许game_id、series_id、blue_total、red_total、blue_won和可选split')
        require(row.get('split', dataset_role) == dataset_role, '比赛行分组与输入组别不符')
        for key in ('game_id', 'series_id'):
            require(isinstance(row[key], str) and row[key].strip() == row[key] and bool(row[key]),
                    key + '须为非空唯一标识')
        require(row['game_id'] not in seen, 'game_id重复，不得重复训练')
        seen.add(row['game_id'])
        gap_probability(row['blue_total'], row['red_total'])
        require(type(row['blue_won']) is bool or type(row['blue_won']) is int and row['blue_won'] in (0, 1),
                'blue_won须为布尔值或0/1')
        result.append({**{key: row[key] for key in fields}, 'blue_won': bool(row['blue_won'])})
    return sorted(result, key=lambda row: row['game_id'])


def _groups(records):
    result = {}
    for row in records:
        result.setdefault(row['series_id'], []).append(row)
    return {key: result[key] for key in sorted(result)}


def _loss(row, k):
    blue, red, y = row['blue_total'], row['red_total'], int(row['blue_won'])
    if blue == 0 or red == 0:
        p = gap_probability(blue, red, k)
        return -math.log(max(1e-15, p if y else 1-p))
    z = math.log(blue / red) + k * (blue-red)
    return max(z, 0) - y*z + math.log1p(math.exp(-abs(z)))


def _objective(groups, k):
    return sum(sum(_loss(row, k) for row in rows) / len(rows) for rows in groups.values()) + .5*(k/.08)**2


def _derivative(groups, k):
    return k/.08**2 + sum(sum((gap_probability(row['blue_total'], row['red_total'], k)-int(row['blue_won'])) *
                              (row['blue_total']-row['red_total'])
                              if row['blue_total'] and row['red_total'] else 0.0
                              for row in rows) / len(rows) for rows in groups.values())


def _fit(groups):
    low, high = 0.0, .20
    if _derivative(groups, low) >= 0:
        return low
    if _derivative(groups, high) <= 0:
        return high
    for _ in range(100):
        midpoint = (low + high) / 2
        if _derivative(groups, midpoint) > 0:
            high = midpoint
        else:
            low = midpoint
    return (low + high) / 2


def _brier(rows, k):
    return sum((gap_probability(row['blue_total'], row['red_total'], k)-int(row['blue_won']))**2
               for row in rows) / len(rows)


def series_brier(rows, k):
    """先算各系列的平均平方误差，再让每个系列占相同权重。"""
    groups = _groups(rows)
    require(bool(groups), '计算误差至少需要一个系列')
    return sum(_brier(group, k) for group in groups.values()) / len(groups)


def fit_gap_profile(records, *, training_cutoff, dataset_role='development'):
    """开发集按系列等权拟合；至少4系列且留一系列Brier严格改善才启用。"""
    iso_date(training_cutoff, 'training_cutoff')
    require(dataset_role == 'development', '拟合只允许development开发集')
    rows = validated_records(records, dataset_role)
    groups = _groups(rows)
    fitted_k = _fit(groups)
    folds = []
    if len(groups) >= 4:
        for index, (heldout, heldout_rows) in enumerate(groups.items(), 1):
            train = {key: value for key, value in groups.items() if key != heldout}
            fold_k = _fit(train)
            folds.append({'fold': index, 'heldout_games': len(heldout_rows),
                          'training_series': len(train), 'k': fold_k,
                          'brier': _brier(heldout_rows, fold_k), 'baseline_brier': _brier(heldout_rows, 0)})
    cv_brier = sum(row['brier'] for row in folds) / len(folds) if folds else None
    baseline_brier = sum(row['baseline_brier'] for row in folds) / len(folds) if folds else None
    improved = cv_brier is not None and cv_brier < baseline_brier
    enabled = fitted_k > 0 and improved
    reason = ('series_holdout_brier_improved' if enabled else 'insufficient_development_series'
              if len(groups) < 4 else 'nonpositive_fitted_slope' if fitted_k == 0 else 'series_holdout_brier_not_improved')
    profile = {'schema': SCHEMA, 'model': MODEL, 'dataset_role': dataset_role,
               'training_cutoff': training_cutoff, 'effective_boundary': 'strictly_after_training_cutoff',
               'enabled': enabled, 'k': fitted_k if enabled else 0.0, 'fitted_k': fitted_k,
               'reason': reason, 'training_counts': {'games': len(rows), 'series': len(groups)},
               'input_sha256': digest(rows), 'objective': dict(OBJECTIVE),
               'fit_objective': _objective(groups, fitted_k), 'baseline_objective': _objective(groups, 0),
               'validation': {'method': 'leave_one_series_out', 'metric': 'equal_series_mean_brier',
                              'required_series': 4, 'brier': cv_brier, 'baseline_brier': baseline_brier,
                              'strictly_improved': improved, 'folds': folds}}
    profile['profile_sha256'] = digest(profile)
    return profile


def validate_gap_profile(profile):
    """拒绝损坏、不同方法或自相矛盾的配置；时点不适用由调用方标记回退。"""
    require(isinstance(profile, dict), 'prediction profile须为对象')
    keys = set(fit_gap_profile([], training_cutoff='2000-01-01'))
    require(set(profile) == keys, 'prediction profile字段不完整或含非方法资料')
    require(profile['schema'] == SCHEMA and profile['model'] == MODEL and
            profile['dataset_role'] == 'development', 'prediction profile模型或开发集标识不符')
    iso_date(profile['training_cutoff'], 'profile.training_cutoff')
    require(profile['effective_boundary'] == 'strictly_after_training_cutoff', 'profile生效边界不符')
    require(profile['objective'] == OBJECTIVE, 'profile拟合方法参数不符')
    for key in ('k', 'fitted_k'):
        require(finite(profile[key]) and 0 <= profile[key] <= .20, 'profile斜率须在0–0.20')
    require(type(profile['enabled']) is bool, 'profile.enabled须为布尔值')
    counts = profile['training_counts']
    require(isinstance(counts, dict) and set(counts) == {'games', 'series'} and
            all(type(counts[key]) is int and counts[key] >= 0 for key in counts) and
            counts['games'] >= counts['series'] and (counts['games'] == 0) == (counts['series'] == 0),
            'profile训练计数无效')
    for key in ('fit_objective', 'baseline_objective'):
        require(finite(profile[key]) and profile[key] >= 0, 'profile目标函数无效')
    require(profile['fit_objective'] <= profile['baseline_objective'] + 1e-12, 'profile拟合目标差于基线')
    cv = profile['validation']
    require(isinstance(cv, dict) and set(cv) == {'method', 'metric', 'required_series', 'brier',
            'baseline_brier', 'strictly_improved', 'folds'} and cv['method'] == 'leave_one_series_out' and
            cv['metric'] == 'equal_series_mean_brier' and cv['required_series'] == 4 and
            type(cv['strictly_improved']) is bool and isinstance(cv['folds'], list), 'profile外推检验格式不符')
    folds = cv['folds']
    require(len(folds) == (counts['series'] if counts['series'] >= 4 else 0), 'profile留一系列折数不符')
    series = set()
    for fold in folds:
        require(isinstance(fold, dict) and set(fold) == {'fold', 'heldout_games', 'training_series',
                'k', 'brier', 'baseline_brier'}, 'profile外推折字段不符')
        require(type(fold['fold']) is int and fold['fold'] == len(series)+1, 'profile外推折序号无效')
        series.add(fold['fold'])
        require(type(fold['heldout_games']) is int and fold['heldout_games'] > 0 and
                type(fold['training_series']) is int and fold['training_series'] == counts['series']-1,
                'profile外推折训练计数不符')
        for key, cap in (('k', .20), ('brier', 1), ('baseline_brier', 1)):
            require(finite(fold[key]) and 0 <= fold[key] <= cap, 'profile外推折数值无效')
    if folds:
        require(sum(f['heldout_games'] for f in folds) == counts['games'], 'profile外推场次不符')
        for key in ('brier', 'baseline_brier'):
            require(finite(cv[key]) and math.isclose(cv[key], sum(f[key] for f in folds)/len(folds), abs_tol=1e-14),
                    'profile外推平均值不符')
    else:
        require(cv['brier'] is None and cv['baseline_brier'] is None, 'profile不足4系列不得声称外推分数')
    improved = bool(folds) and cv['brier'] < cv['baseline_brier']
    require(cv['strictly_improved'] == improved, 'profile外推改善标识不符')
    enabled = improved and profile['fitted_k'] > 0
    require(profile['enabled'] == enabled and profile['k'] == (profile['fitted_k'] if enabled else 0),
            'profile启用门槛或斜率不符')
    expected_reason = ('series_holdout_brier_improved' if enabled else 'insufficient_development_series'
                       if counts['series'] < 4 else 'nonpositive_fitted_slope' if profile['fitted_k'] == 0
                       else 'series_holdout_brier_not_improved')
    require(profile['reason'] == expected_reason, 'profile启用原因不符')
    require(isinstance(profile['input_sha256'], str) and len(profile['input_sha256']) == 64 and
            all(c in '0123456789abcdef' for c in profile['input_sha256']), 'profile输入哈希无效')
    require(profile['profile_sha256'] == digest({key: value for key, value in profile.items() if key != 'profile_sha256'}),
            'profile完整性哈希不符')
    return profile


def resolve_gap_profile(profile=None, *, as_of=None):
    """返回可用斜率和可展示的回退原因；不对未知时点猜测。"""
    if as_of is not None:
        iso_date(as_of, 'prediction_as_of')
    audit = {'model': MODEL, 'as_of': as_of, 'applied': False, 'k': 0.0,
             'status': 'original_ratio', 'reason': 'no_profile', 'profile': None}
    if profile is None:
        return audit
    validate_gap_profile(profile)
    audit['profile'] = {key: profile[key] for key in ('profile_sha256', 'input_sha256', 'training_cutoff',
                         'training_counts', 'fitted_k', 'enabled', 'reason', 'validation')}
    if as_of is None:
        audit['reason'] = 'unknown_prediction_date'
    elif profile['training_cutoff'] >= as_of:
        audit['reason'] = 'profile_not_strictly_before_prediction'
    elif not profile['enabled']:
        audit['reason'] = profile['reason']
    else:
        audit.update(applied=True, k=profile['k'], status='development_sample_conversion', reason='eligible_development_fit')
    return audit
