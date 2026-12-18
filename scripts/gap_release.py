"""发布默认参数前，隔离开发期拟合与独立检验的启用决定。"""
from gap_calibration import digest, finite, iso_date, require, series_brier, validated_records, validate_gap_profile


SCHEMA = 'gap-release-v1'
SCALE_SCHEMA = 'gap-scale-release-v1'


def make_release(profile, *, verified_through, paired_games, old_hits, new_hits, old_brier, new_brier):
    validate_gap_profile(profile)
    iso_date(verified_through, '独立检验截止日')
    if verified_through <= profile['training_cutoff'] or type(paired_games) is not int or paired_games < 0:
        raise ValueError('独立检验须晚于开发期，配对数须为非负整数')
    if paired_games:
        if not all(finite(x) and 0 <= x <= paired_games and float(2*x).is_integer() for x in (old_hits,new_hits)):
            raise ValueError('方向命中计数与配对数不相容')
        if not all(finite(x) and 0 <= x <= 1 for x in (old_brier,new_brier)):
            raise ValueError('独立检验的概率平均平方误差无效')
    elif any(x is not None for x in (old_hits,new_hits,old_brier,new_brier)):
        raise ValueError('无配对时不填写命中数或误差')
    review=dict(paired_games=paired_games,old_hits=old_hits,new_hits=new_hits,
                old_brier=old_brier,new_brier=new_brier,verified_through=verified_through)
    accepted=bool(profile['enabled'] and paired_games and new_hits>old_hits and new_brier<old_brier)
    result=dict(schema=SCHEMA,development=profile,independent=review,accepted=accepted)
    result['release_sha256']=digest(result)
    return result


def _dated_rows(records, role):
    require(isinstance(records, list) and bool(records), '每组须有已评分的比赛记录')
    scores, dates = [], {}
    for row in records:
        require(isinstance(row, dict) and 'date' in row, '比赛记录缺少赛日')
        game_date = iso_date(row['date'], '赛日')
        scores.append({key:value for key,value in row.items() if key != 'date'})
        require(isinstance(row.get('game_id'), str), '缺少比赛标识')
        dates[row['game_id']] = game_date
    return validated_records(scores, role), dates


def _scale_summary(profile, *, verified_from, verified_through, games, series,
                   baseline_brier, candidate_brier, input_sha256):
    validate_gap_profile(profile)
    iso_date(verified_from, '独立检验开始日')
    iso_date(verified_through, '独立检验截止日')
    require(profile['training_cutoff'] < verified_from <= verified_through, '检验系列须晚于开发期')
    require(type(games) is int and type(series) is int and 0 < series <= games, '独立检验计数无效')
    require(all(finite(v) and 0 <= v <= 1 for v in (baseline_brier, candidate_brier)), '概率误差无效')
    require(isinstance(input_sha256, str) and len(input_sha256) == 64 and
            all(c in '0123456789abcdef' for c in input_sha256), '独立检验记录的哈希无效')
    review = dict(verified_from=verified_from, verified_through=verified_through, games=games, series=series,
                  baseline_brier=baseline_brier, candidate_brier=candidate_brier, input_sha256=input_sha256)
    accepted = profile['enabled'] and series >= profile['validation']['required_series'] and candidate_brier < baseline_brier
    result = dict(schema=SCALE_SCHEMA, development=profile, independent=review, accepted=accepted)
    result['release_sha256'] = digest(result)
    return result


def make_scale_release(profile, development_rows, holdout_rows):
    """两种概率共用逐局原分，复核封存的开发资料与较晚且互斥的系列。每行额外提供 date。"""
    validate_gap_profile(profile)
    dev, dev_dates = _dated_rows(development_rows, 'development')
    check, check_dates = _dated_rows(holdout_rows, 'holdout')
    require(digest(dev) == profile['input_sha256'] and max(dev_dates.values()) <= profile['training_cutoff'],
            '开发评分或日期与封存的参数不符')
    check_series = {r['series_id'] for r in check}
    require(dev_dates.keys().isdisjoint(check_dates) and check_series.isdisjoint(r['series_id'] for r in dev),
            '开发与独立检验的小局及系列必须互不重叠')
    return _scale_summary(profile, verified_from=min(check_dates.values()), verified_through=max(check_dates.values()),
                          games=len(check), series=len(check_series), baseline_brier=series_brier(check, 0),
                          candidate_brier=series_brier(check, profile['k']),
                          input_sha256=digest([dict(r, date=check_dates[r['game_id']]) for r in check]))


def read_release(stored, as_of):
    """原始开发参数可用于事先登记的试算；正式发布额外遵守独立检验截止日。"""
    if not isinstance(stored,dict) or stored.get('schema') not in (SCHEMA, SCALE_SCHEMA):
        return stored,None
    if as_of is not None:
        iso_date(as_of,'预测日期')
    if set(stored)!={'schema','development','independent','accepted','release_sha256'}:
        raise ValueError('发布参数字段无效')
    scale_only = stored['schema'] == SCALE_SCHEMA
    rebuild = _scale_summary if scale_only else make_release
    try:
        rebuilt=rebuild(stored['development'],**stored['independent'])
    except TypeError as exc:
        raise ValueError('缺少独立检验摘要') from exc
    if rebuilt!=stored:
        raise ValueError('发布参数完整性或启用条件不一致')
    if as_of is None or as_of<=stored['independent']['verified_through']:
        return None,'release_not_yet_available'
    if stored['development']['enabled']:
        if not stored['accepted']:
            return None,'independent_scale_not_supported' if scale_only else 'independent_gate_not_met'
        if scale_only:
            return stored['development'],'eligible_independent_scale'
    return stored['development'],None
