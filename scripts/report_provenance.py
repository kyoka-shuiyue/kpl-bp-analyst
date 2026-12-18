#!/usr/bin/env python3
"""核对报告引用的统计与当前快照；v4核验基础指数，v5机制评分保持未复核状态。"""
import json
import math
from pathlib import Path
from pure_hero_strength import pure_strength
from aggregate_games import hero_family


TOLERANCE = 1e-5
VERSION_V4 = 'kpl-bp-v4-20261030'
VERSION_V5 = 'kpl-bp-v5-20261031'
VERSION_V6 = 'kpl-bp-v6-20261031'
VERSION_PURE = 'kpl-bp-pure-v1-20261106'
ROLES = {'对抗路', '打野', '中路', '发育路', '游走'}
STAT_FIELDS = ('picks', 'wins', 'losses', 'win_rate', 'pick_rate', 'bp_rate')


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _same(actual, expected):
    if _number(actual) and _number(expected):
        return math.isclose(actual, expected, rel_tol=0, abs_tol=TOLERANCE)
    return type(actual) is type(expected) and actual == expected


def _read(path):
    try:
        document = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f'无法读取溯源文件 {path.name}：{exc}') from exc
    _require(isinstance(document, dict), f'{path.name}：需要JSON对象')
    return document


def _referenced(data_dir, filename):
    _require(isinstance(filename, str) and filename.strip(), 'manifest缺少统计文件指针')
    path = (data_dir / filename).resolve()
    _require(path.is_relative_to(data_dir.resolve()), '统计文件指针必须位于references/data内')
    return _read(path)


def _rows(document, name):
    rows = document.get('rows')
    _require(isinstance(rows, list), f'{name}：缺少英雄×位置记录')
    result = {}
    for row in rows:
        _require(isinstance(row, dict), f'{name}：英雄记录须为对象')
        hero, role = row.get('hero'), row.get('role')
        _require(isinstance(hero, str) and hero.strip() and isinstance(role, str) and role in ROLES,
                 f'{name}：英雄名称或位置无效')
        key = (hero, role)
        _require(key not in result, f'{name}：重复英雄×位置 {hero}/{role}')
        result[key] = row
    return result


def _statistics(row, label):
    stats = {key: row.get(key) for key in STAT_FIELDS}
    picks, wins = stats['picks'], stats['wins']
    if picks is None:
        _require(wins is None and stats['losses'] is None, f'{label}：未知P不能附带W/L')
    else:
        _require(type(picks) is int and picks >= 0 and type(wins) is int and 0 <= wins <= picks,
                 f'{label}：P/W须为有效整数')
        losses = picks - wins
        _require(stats['losses'] is None or type(stats['losses']) is int and stats['losses'] == losses,
                 f'{label}：P/W/L不一致')
        stats['losses'] = losses
        if picks:
            _require(_same(stats['win_rate'], wins / picks), f'{label}：胜率与W/P不一致')
        else:
            _require(stats['win_rate'] is None, f'{label}：零出场胜率须为null')
    for key in ('win_rate', 'pick_rate', 'bp_rate'):
        value = stats[key]
        _require(value is None or _number(value) and 0 <= value <= 1,
                 f'{label}/{key}：须为0–1比例或null')
    return stats


def _load_pool(data_dir, pointer, pool):
    _require(isinstance(pointer, dict), f'manifest缺少{pool}指针')
    data_date = pointer.get('data_date')
    _require(isinstance(data_date, str) and data_date.strip(), f'{pool}指针缺少数据日期')
    raw = _referenced(data_dir, pointer.get('input'))
    index = _referenced(data_dir, pointer.get('index'))
    metadata = index.get('metadata')
    _require(isinstance(metadata, dict), f'{pool}指数缺少metadata')
    for label, document in (('input', raw), ('index', metadata)):
        _require(document.get('pool') == pool, f'{pool}/{label}：统计环境不符')
        _require(document.get('data_date') == data_date,
                 f'{pool}/{label}：数据日期与manifest当前指针不符')
    for key in ('role_scope', 'bp_scope', 'source_file', 'games'):
        _require(raw.get(key) == metadata.get(key), f'{pool}：input/index的{key}不一致')
    formula = pointer.get('formula_version')
    if formula is not None:
        _require(index.get('formula_version') == formula, f'{pool}：指数公式版本与manifest不符')
    return {
        'pointer': pointer,
        'raw': raw,
        'input_rows': _rows(raw, pointer['input']),
        'index_rows': _rows(index, pointer['index']),
        'data_date': data_date,
    }


def _statistical_row(dataset, hero, role):
    key = (hero, role)
    raw = dataset['input_rows'].get(key)
    index = dataset['index_rows'].get(key)
    _require(raw is not None and index is not None,
             f'{hero}/{role}：当前来源无该英雄×位置指数，不得用英雄总体P代替位置P')
    stats = _statistics(raw, f'{hero}/{role}/input')
    indexed = _statistics(index, f'{hero}/{role}/index')
    _require(all(_same(stats[key], indexed[key]) for key in STAT_FIELDS),
             f'{hero}/{role}：当前input/index统计不一致')
    strength = index.get('strength_index')
    _require(_number(strength) and 0 <= strength <= 10, f'{hero}/{role}：当前指数无效')
    return stats, strength


def _check_date(profile, expected, hero, pool):
    fields = ['data_date', 'source_date', 'strength_data_date', f'{pool}_data_date']
    for key in fields:
        if key in profile:
            _require(profile[key] == expected, f'{hero}/{key}：输入日期不是当前所选来源日期')


def _check_kpl_counts(profile, stats, hero):
    _require(type(profile.get('kpl_role_games')) is int and profile['kpl_role_games'] == stats['picks'],
             f'{hero}：kpl_role_games与当前职业同位置P不符')
    for field, statistic in (('kpl_wins', 'wins'), ('kpl_losses', 'losses')):
        if field in profile:
            _require(type(profile[field]) is int and profile[field] == stats[statistic],
                     f'{hero}：{field}与当前职业同位置计数不符')


def _check_optional_kpl_counts(profile, stats, hero):
    """For v5, verify every supplied career count while allowing omitted counts."""
    for field, statistic in (('kpl_role_games', 'picks'), ('kpl_wins', 'wins'), ('kpl_losses', 'losses')):
        if field in profile:
            _require(profile[field] is None or type(profile[field]) is int,
                     f'{hero}：{field}须为整数或null')
            _require(_same(profile[field], stats[statistic]),
                     f'{hero}：{field}与当前职业同位置计数不符')


def annual_hero_context(ratings, hero, role, skill_dir=None, use_peak1000=True, manifest=None):
    """单英雄同一路径：总体原数、本路缺失判定和独立千强旁证。"""
    _require(role in ROLES, '单英雄查阅需要明确的实际分路')
    root = Path(skill_dir) if skill_dir is not None else Path(__file__).resolve().parents[1]
    data_dir = root / 'references/data'
    manifest = manifest if manifest is not None else _read(data_dir / 'manifest.json')
    row = next((r for r in ratings['heroes'] if r['hero'] == hero and r['role'] == role), None)
    total = ratings.get('hero_totals', {}).get(hero)
    known_absent = row is None and total is not None and total.get('unknown_role_picks') == 0
    stats = dict(row) if row is not None else {
        **dict.fromkeys(STAT_FIELDS), **(total or {}), 'score': None,
        'picks': 0 if known_absent else None, 'wins': 0 if known_absent else None,
        'losses': 0 if known_absent else None, 'win_rate': None,
        'pick_rate': 0 if known_absent else None,
        'bp_rate': total['bp_games']/ratings['games'] if total else None}
    stats.update(hero=hero, role=role, strength_source='annual_coach_statistics', data_date=ratings['cutoff'],
                 statistics_verified=total is not None, verified=row is not None,
                 statistics_source_row_found=row is not None, hero_total_found=total is not None,
                 role_row_found=row is not None, role_counts_known=row is not None or known_absent,
                 score_eligible=row is not None and row.get('score') is not None)
    if row is None or row['picks'] < 5:
        pointer = manifest.get('peak1000_snapshot')
        status = {'data_date': pointer.get('data_date') if pointer else None,
                  'candidate_role': role, 'role_scope': 'candidate_filter',
                  'source_url': None, 'row_found': False, **dict.fromkeys(STAT_FIELDS)}
        if not use_peak1000:
            status['status'] = 'declined'
        elif not pointer:
            status['status'] = 'unavailable'
        elif (pointer.get('data_date', '') > ratings['cutoff'] or
              ratings.get('before_date') is not None and pointer.get('data_date', '') >= ratings['before_date'] or
              ratings.get('before_game_date') is not None and pointer.get('data_date', '') >= ratings['before_game_date']):
            status['status'] = 'future_snapshot_not_used'
        else:
            peak = _load_pool(data_dir, pointer, 'peak1000')
            candidate = peak['input_rows'].get((hero, role))
            status.update(_statistics(candidate, f'{hero}/{role}/peak1000') if candidate else dict.fromkeys(STAT_FIELDS))
            status.update(status='retrieved' if candidate else 'no_row', row_found=candidate is not None,
                          source_file=peak['pointer']['input'], source_url=peak['raw'].get('source_url'))
        stats['peak_statistics'] = status
    return stats


def annual_context(matchup, ratings, skill_dir=None):
    """保留英雄总体与本路计数的边界，千强只作为截止日内的独立旁证。"""
    from aggregate_games import hero_family
    root = Path(skill_dir) if skill_dir is not None else Path(__file__).resolve().parents[1]
    data_dir = root / 'references/data'
    manifest = _read(data_dir / 'manifest.json')
    sources = list(ratings['sources']); heroes = {}; picks = []
    for side in ('blue', 'red'):
        roles = matchup.get(side, {}).get('roles', {})
        _require(isinstance(roles, dict) and set(roles) == ROLES and
                 all(isinstance(h,str) and h.strip() for h in roles.values()) and
                 len({hero_family(h) for h in roles.values()}) == 5,
                 f'{side}：需要完整五位置，元流多职业共用一个选择名额')
        picks.extend(hero_family(h) for h in roles.values()); heroes[side] = {}
        for role, hero in roles.items():
            profile = matchup[side].get('hero_profiles', {}).get(hero, {})
            opted_out = matchup.get('use_peak1000') is False or profile.get('use_peak1000') is False or profile.get('peak_lookup') in ('declined','disabled','refused')
            stats = annual_hero_context(ratings, hero, role, root, not opted_out, manifest)
            heroes[side][hero] = stats
            peak_url = stats.get('peak_statistics', {}).get('source_url')
            if peak_url and not any(source['url'] == peak_url for source in sources):
                sources.append({'title': '低样本千强独立旁证（候选分路筛选，不代入年总主分）', 'url': peak_url})
    _require(matchup.get('mode') in ('draft','ultimate'), '需明确普通/巅峰模式')
    _require(matchup['mode']=='ultimate' or len(set(picks))==10, '普通征召不可跨队镜像或重复多职业家族')
    return {**{k:ratings[k] for k in ('source_snapshot_id','source_cutoff','before_date','before_game','before_game_date','before_game_number','before_game_series_id','effective_scope','scope_id') if k in ratings},
            'formula_version': 'kpl-bp-annual-coach-v1', 'snapshot_id': ratings['snapshot_id'],
            'is_latest_snapshot': ratings['snapshot_id'] == manifest['latest_snapshot']['id'],
            'data_cutoff': ratings['cutoff'], 'normal_games': ratings['games'],
            'ultimate_games': ratings['ultimate_games'], 'total_games': ratings['games']+ratings['ultimate_games'],
            'series': ratings['series'], 'heroes': heroes, 'sources': sources, 'patch': ratings.get('patch'),
            'scope_note': '仅选定年总普通BP；实际分路出场，禁用按英雄总体；巅峰对决单列。'}


def build_context(matchup, skill_dir=None):
    """返回当前来源上下文；统计引用错误时抛出ValueError，不修改输入或文件。

    v4的verified只证明基础参考分命中当前源，不验证输出/承伤或预测准确率。
    v5只核对统计引用，statistics_verified不验证机制能力分；无源行时所有统计值保持null。
    可选结构化日期data_date/source_date/strength_data_date及kpl_data_date、
    peak1000_data_date必须与所选来源一致；自由文本data_scope不用于猜测日期。
    """
    _require(isinstance(matchup, dict), 'matchup须为原始v4/v5对象')
    from score_bp import is_annual_input
    if 'before_game' in matchup:
        _require(matchup['before_game'] is not None, 'before_game不可为null')
    if 'before_date' in matchup:
        _require(matchup['before_date'] is not None, 'before_date不可为null')
    if is_annual_input(matchup):
        from annual_coach_strength import matchup_ratings
        ratings = matchup_ratings(matchup, skill_dir)
        return annual_context(matchup, ratings, skill_dir)
    _require('before_date' not in matchup and 'before_game' not in matchup, '旧人工公式不支持赛前时点，请使用年总统计入口')
    formula_version = matchup.get('formula_version')
    _require(formula_version in (VERSION_V4, VERSION_V5, VERSION_V6, VERSION_PURE), '未知的BP评分/无数字版本')
    skill_dir = Path(skill_dir) if skill_dir is not None else Path(__file__).resolve().parents[1]
    data_dir = skill_dir / 'references' / 'data'
    manifest = _read(data_dir / 'manifest.json')
    snapshot = manifest.get('latest_snapshot')
    role_pointer = manifest.get('role_index')
    selected = matchup.get('statistics_snapshot')
    if selected is not None:
        _require(isinstance(selected, str) and selected.strip(), 'statistics_snapshot须为明确的快照ID')
        if not isinstance(snapshot, dict) or selected != snapshot.get('id'):
            registry = manifest.get('snapshot_registry', {})
            historical = registry.get(selected) if isinstance(registry, dict) else None
            _require(isinstance(historical, dict), '指定统计快照不存在，不能静默改用当前数据')
            snapshot = historical.get('snapshot')
            role_pointer = historical.get('role_index')
    _require(isinstance(snapshot, dict), 'manifest缺少latest_snapshot，不能退回根级历史日期')
    for key in ('id', 'last_completed_date'):
        _require(isinstance(snapshot.get(key), str) and snapshot[key].strip(), f'当前快照缺少{key}')
    _require(selected is None or snapshot['id'] == selected, '指定快照ID与登记元数据不一致')
    for key in ('draft_games', 'ultimate_games', 'games', 'series'):
        _require(type(snapshot.get(key)) is int and snapshot[key] >= 0, f'当前快照{key}须为非负整数')
    _require(snapshot['draft_games'] + snapshot['ultimate_games'] == snapshot['games'],
             '当前快照普通/巅峰局数之和与总局数不符')
    kpl = _load_pool(data_dir, role_pointer, 'kpl')
    _require(kpl['data_date'] == snapshot['last_completed_date'], '职业分路库日期未命中latest_snapshot')
    _require(kpl['raw'].get('role_scope') == 'actual_position', '职业分路库不是实际位置统计')
    _require(kpl['raw'].get('games') == snapshot['draft_games'] == kpl['pointer'].get('games'),
             '职业分路库分母与当前普通BP局数不符')
    _require(kpl['raw'].get('source_file') == snapshot.get('draft_bp') and snapshot.get('draft_bp'),
             '职业分路库未引用latest_snapshot.draft_bp')
    datasets = {'kpl': kpl}
    sources = []

    def add_source(dataset, title):
        url = dataset['raw'].get('source_url')
        _require(isinstance(url, str) and url.startswith(('https://', 'http://')), '统计来源缺少有效原始URL')
        if not any(source['url'] == url for source in sources):
            sources.append({'title': title, 'url': url})

    add_source(kpl, 'KPL职业同位置统计')
    heroes = {}
    for side in ('blue', 'red'):
        team = matchup.get(side)
        _require(isinstance(team, dict), f'{side}：缺少队伍对象')
        roles, profiles = team.get('roles'), team.get('hero_profiles',{})
        _require(isinstance(roles, dict) and set(roles) == ROLES,
                 f'{side}：需要完整五位置roles')
        _require(all(isinstance(hero, str) and hero.strip() for hero in roles.values())
                 and len(set(roles.values())) == 5, f'{side}：五英雄名称须有效且唯一')
        _require(isinstance(profiles, dict) and (set(profiles) == set(roles.values()) or formula_version == VERSION_V6 and not profiles),
                 f'{side}：hero_profiles需与roles中的五英雄一致')
        heroes[side] = {}
        for role, hero in roles.items():
            profile = profiles.get(hero,{'role':role})
            _require(isinstance(profile, dict) and profile.get('role') == role,
                     f'{hero}：档案位置与roles不符')
            source = profile.get('strength_source')
            strength = profile.get('strength')
            if formula_version != VERSION_V6:
                _require(_number(strength) and 0 <= strength <= 10, f'{hero}：基础分须为0–10有限数')
            if formula_version in (VERSION_V5, VERSION_V6, VERSION_PURE):
                if formula_version == VERSION_PURE:
                    _require(_same(strength,pure_strength(profile)),f'{hero}：纯强度与档位依据不一致')
                if formula_version == VERSION_V5:
                    _require(source == 'mechanism_baseline', f'{hero}：v5基础分来源须为mechanism_baseline')
                    _require(profile.get('rating_basis') == 'analyst', f'{hero}：v5评分性质须为analyst')
                row = kpl['input_rows'].get((hero, role))
                stats = _statistics(row, f'{hero}/{role}/input') if row is not None else dict.fromkeys(STAT_FIELDS)
                _check_optional_kpl_counts(profile, stats, hero)
                source_file = kpl['pointer']['input']
                data_date = kpl['data_date']
                verified = False
                peak_statistics = None
                low_sample = stats['picks'] is None or stats['picks'] < 5
                if low_sample and profile.get('peak_lookup') == 'retrieved':
                    if 'peak1000' not in datasets:
                        datasets['peak1000'] = _load_pool(data_dir, manifest.get('peak1000_snapshot'), 'peak1000')
                    peak_dataset = datasets['peak1000']
                    if peak_dataset['data_date'] > snapshot['last_completed_date']:
                        peak_statistics = {**dict.fromkeys(STAT_FIELDS), 'row_found': False,
                            'status': 'future_snapshot_not_used', 'data_date': peak_dataset['data_date'],
                            'source_url': None}
                    else:
                        add_source(peak_dataset, '巅峰千强候选统计（独立旁证，样本量可能未知）')
                        peak_row = peak_dataset['input_rows'].get((hero, role))
                        peak_stats = _statistics(peak_row, f'{hero}/{role}/peak1000') if peak_row is not None else dict.fromkeys(STAT_FIELDS)
                        peak_statistics = {**peak_stats, 'row_found': peak_row is not None,
                            'source_file': peak_dataset['pointer']['input'], 'data_date': peak_dataset['data_date'],
                            'source_url': peak_dataset['raw'].get('source_url')}
                hero_context = {
                    'role': role,
                    'strength_source': source if formula_version in (VERSION_V5,VERSION_PURE) else 'not_scored',
                    'source_file': source_file,
                    'data_date': data_date,
                    **stats,
                    'rating_basis': 'analyst' if formula_version in (VERSION_V5,VERSION_PURE) else 'not_scored',
                    'statistics_verified': row is not None,
                    'statistics_source_row_found': row is not None,
                    'mechanism_reviewed': False,
                    'verified': False,
                }
                if peak_statistics is not None:
                    hero_context['peak_statistics'] = peak_statistics
                heroes[side][hero] = hero_context
                continue

            _require(source in ('kpl_role', 'peak1000_reference', 'mechanism_assumption'),
                     f'{hero}：未知基础分来源')
            if source == 'mechanism_assumption':
                row = kpl['input_rows'].get((hero, role))
                stats = _statistics(row, f'{hero}/{role}') if row is not None else dict.fromkeys(STAT_FIELDS)
                source_file = kpl['pointer']['input'] if row is not None else None
                data_date = kpl['data_date'] if row is not None else None
                verified = False
            else:
                if source == 'kpl_role':
                    dataset = kpl
                else:
                    if 'peak1000' not in datasets:
                        datasets['peak1000'] = _load_pool(data_dir, manifest.get('peak1000_snapshot'), 'peak1000')
                        add_source(datasets['peak1000'], '巅峰千强候选参考（非实际分路样本）')
                    dataset = datasets['peak1000']
                    _require(dataset['data_date'] <= snapshot['last_completed_date'], '千强主参考日期晚于所选历史统计，不能引入未来数据')
                stats, expected = _statistical_row(dataset, hero, role)
                _require(_same(strength, expected), f'{hero}/{role}：基础分与当前来源精确指数不符')
                if source == 'kpl_role':
                    _require(stats['picks'] is not None and stats['picks'] >= 5,
                             f'{hero}/{role}：职业参考分须有至少5场同位置样本')
                    _check_kpl_counts(profile, stats, hero)
                _check_date(profile, dataset['data_date'], hero, dataset['raw']['pool'])
                source_file = dataset['pointer']['index']
                data_date = dataset['data_date']
                verified = True
            heroes[side][hero] = {
                'role': role,
                'strength_source': source,
                'source_file': source_file,
                'data_date': data_date,
                **stats,
                'verified': verified,
            }
    return {
        'snapshot_id': snapshot['id'],
        'is_latest_snapshot': snapshot['id'] == manifest['latest_snapshot']['id'],
        'data_cutoff': snapshot['last_completed_date'],
        'normal_games': snapshot['draft_games'],
        'ultimate_games': snapshot['ultimate_games'],
        'total_games': snapshot['games'],
        'series': snapshot['series'],
        'patch': kpl['raw'].get('patch') if kpl['raw'].get('patch') is not None else snapshot.get('patch'),
        'heroes': heroes,
        'sources': sources,
    }
