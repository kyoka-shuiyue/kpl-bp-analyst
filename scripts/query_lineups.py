#!/usr/bin/env python3
"""查年总同队组合、对阵、分路，或按小局 ID 查官方 BP 四阶段。"""
import argparse
from collections import Counter
import json
from pathlib import Path

from annual_coach_strength import ROLES, load_ratings, played_before_game, read_games, select_snapshot


ROOT = Path(__file__).resolve().parents[1]


def _registered_document(folder, snapshot, key, source=None):
    if not snapshot.get(key):
        raise ValueError(f'所选快照没有登记 {key} 资料')
    if source is not None and Path(source).resolve() != (folder / snapshot[key]).resolve():
        raise ValueError(f'输入文件与所选快照登记的 {key} 资料不符')
    return read_games(folder, snapshot, key)


def query_snapshot(heroes, opponents=(), *, snapshot_id=None, before_date=None,
                   before_game=None, skill_dir=ROOT, source=None):
    """普通阵容库按年总评分的同一截止点切片，巅峰只可作为截断目标。"""
    folder = Path(skill_dir) / 'references/data'
    snapshot = select_snapshot(folder, snapshot_id)
    document = _registered_document(folder, snapshot, 'lineups', source)
    ratings = load_ratings(skill_dir, snapshot['id'], before_date, before_game)
    drafts = _registered_document(folder, snapshot, 'draft_bp')['games']
    by_id = {g['game_id']: g for g in drafts}
    rows = document['games']
    if (document.get('last_completed_date') != snapshot['last_completed_date'] or
            len(rows) != len(drafts) or len(by_id) != len(drafts) or
            {g['game_id'] for g in rows} != set(by_id)):
        raise ValueError('阵容库与普通 BP 快照的截止日或小局集合不符')
    target = None
    if before_game is not None:
        target = {'date': ratings['before_game_date'], 'series_id': ratings['before_game_series_id'],
                  'game_number': ratings['before_game_number']}
    selected = []
    for row in rows:
        game = by_id[row['game_id']]
        if (row['mode'] != 'draft' or row['date'] != game['date'] or
                row['schedule_id'] != game['series_id'] or row['round'] != game['game_number'] or
                row['source_url'] != game['source_url']):
            raise ValueError(f"{row['game_id']} 阵容库与普通 BP 小局不符")
        if before_date is not None and game['date'] >= before_date:
            continue
        if target is not None and not played_before_game(game, target):
            continue
        selected.append(row)
    if len(selected) != ratings['games']:
        raise ValueError('阵容库与年总评分的截止范围不符')
    keys = ('snapshot_id', 'cutoff', 'source_snapshot_id', 'source_cutoff', 'effective_scope',
            'scope_id', 'before_date', 'before_game', 'before_game_date', 'before_game_series_id',
            'before_game_number')
    return {**{k: ratings[k] for k in keys if k in ratings},
            **query({'games': selected}, heroes, opponents)}


def query(document, heroes, opponents=()):
    target, against = set(heroes), set(opponents)
    if not target or len(target) != len(heroes) or len(target) > 5:
        raise ValueError('需提供1–5个不同目标英雄')
    if len(against) != len(opponents) or len(against) > 5:
        raise ValueError('对方需为0–5个不同英雄')
    games = document.get('games')
    if not isinstance(games, list):
        raise ValueError('缺少games列表')
    seen = set()
    records = []
    teams = Counter()
    rivals = Counter()
    roles = {h: Counter() for h in heroes}
    for g in games:
        gid = g.get('game_id')
        if not gid or gid in seen:
            raise ValueError('小局ID为空或重复')
        seen.add(gid)
        if g.get('winner_team_id') is None or g['winner_team_id'] not in (g['team_a_id'], g['team_b_id']):
            raise ValueError(f'{gid}:胜方与两支队伍不符')
        for side, other in (('a','b'), ('b','a')):
            lineup = g[f'team_{side}_heroes']
            opposing = g[f'team_{other}_heroes']
            if len(lineup) != 5 or len({h['hero'] for h in lineup}) != 5:
                raise ValueError(f'{gid}:阵容不完整或重复')
            if not target <= {h['hero'] for h in lineup} or not against <= {h['hero'] for h in opposing}:
                continue
            team = g[f'team_{side}_name']
            opponent = g[f'team_{other}_name']
            teams[team] += 1
            rivals[opponent] += 1
            for h in lineup:
                if h['hero'] in roles:
                    roles[h['hero']][h.get('role') or '未知'] += 1
            records.append({'game_id': gid, 'date': g.get('date'), 'stage': g.get('stage_name'),
                            'mode': g.get('mode'), 'team': team, 'opponent': opponent,
                            'won': g['winner_team_id'] == g[f'team_{side}_id'],
                            'source_url': g.get('source_url')})
    counts = appearance_counts(records)
    modes = {r['mode'] or 'unknown' for r in records}
    return {'target_heroes': heroes, 'opponent_heroes': list(opponents), 'games_in_source': len(games),
            'n': counts['team_appearances'], **counts,
            'by_mode': {mode: appearance_counts([r for r in records if (r['mode'] or 'unknown') == mode])
                        for mode in sorted(modes)},
            'teams': dict(teams), 'opponents': dict(rivals), 'role_counts': {h: dict(v) for h,v in roles.items()},
            'records': records, 'scope': 'n 为队伍侧出场次数，胜率以队伍侧为分母。出现小局数按 game_id 去重。',
            'limits': '同队或对立阵容的共现记录；队伍实力、选边和版本可能影响结果。A/B 标签本身不证明红蓝方。'}


def appearance_counts(records):
    n = len(records)
    wins = sum(r['won'] for r in records)
    return {'team_appearances': n, 'distinct_games': len({r['game_id'] for r in records}),
            'wins': wins, 'losses': n - wins, 'win_rate': wins / n if n else None}


def game_phases(document, game_id):
    if 'ordinary_games' not in document or not isinstance(document.get('games'), list):
        raise ValueError('查阶段需使用所选快照的 draft_phases 资料')
    matches = [g for g in document['games']
               if game_id in (g['game_id'], g['official_game_id'], g['battle_id'])]
    if len(matches) != 1:
        raise ValueError(f'快照中未找到唯一的小局 {game_id}')
    return {'snapshot_id': document['snapshot_id'], 'cutoff': document['cutoff'],
            'scope': document['scope'], **matches[0]}


def _check_roles(matchup, data_dir, snapshot, record, reversed_sides):
    """阶段只记录选禁成员。分路另查同一快照的逐局 BP，按输入侧报告差异。"""
    unavailable = {'role_status': 'unavailable', 'role_reason': '未能用同一快照的逐局资料核实全部分路。'}
    try:
        key = 'draft_bp' if record['mode'] == 'draft' else 'ultimate_bp'
        document = _registered_document(data_dir, snapshot, key)
        matches = [g for g in document['games'] if g['game_id'] == record['game_id']]
    except (ValueError, OSError, KeyError, TypeError):
        return unavailable
    if len(matches) != 1 or document.get('last_completed_date') != snapshot['last_completed_date']:
        return unavailable
    game = matches[0]
    if any(game.get(k) != record[k] for k in ('date', 'mode', 'source_url')):
        return unavailable
    teams = ('blue', 'red')
    conflicts = []
    complete = True
    for side, official in zip(teams, teams[::-1] if reversed_sides else teams):
        team = game.get(official, {})
        given = matchup[side]['roles']
        if (team.get('team') != record[official + '_team'] or
                set(team.get('picks', [])) != set(given.values()) or set(given) != set(ROLES)):
            return unavailable
        positions = team.get('roles') or {}
        for role, hero in given.items():
            known = positions.get(hero)
            if known not in ROLES:
                complete = False
            elif known != role:
                conflicts.append({'side': side, 'hero': hero, 'input_role': role, 'recorded_role': known})
    if conflicts:
        return {'role_status': 'conflict', 'role_reason': '选人名单吻合，但输入分路与逐局记录冲突。',
                'role_conflicts': conflicts}
    if not complete:
        return unavailable
    return {'role_status': 'verified', 'role_reason': '双方十人分路均与逐局记录一致。'}


def report_draft_process(matchup, data_dir, snapshot):
    """有小局编号或赛日时，再用两边十人核实阶段记录；保留官方阵营。"""
    game_id = matchup.get('game_id')
    day = matchup.get('presentation', {}).get('match_date')
    if not game_id and not day:
        return {'status': 'unavailable', 'reason': '需要小局编号或比赛日期才能核对这场的选禁过程。'}
    if not snapshot.get('draft_phases'):
        return {'status': 'unavailable', 'reason': '所选统计存档没有分阶段选禁资料。'}
    try:
        document = _registered_document(data_dir, snapshot, 'draft_phases')
    except (ValueError, OSError, KeyError, TypeError):
        return {'status': 'unavailable', 'reason': '所选存档登记的阶段资料无法读取或未通过校验。'}
    if document.get('snapshot_id') != snapshot['id'] or document.get('cutoff') != snapshot['last_completed_date']:
        return {'status': 'unavailable', 'reason': '阶段资料的存档编号或截止日与所选存档不符。'}
    if game_id:
        try:
            candidates = [game_phases(document, game_id)]
        except ValueError:
            return {'status': 'unavailable', 'reason': '所选存档中没有唯一对应此编号的小局。'}
    else:
        candidates = [g for g in document['games'] if g['date'] == day]

    teams = ('blue', 'red')
    rosters = [set(matchup[side]['roles'].values()) for side in teams]
    matches = []
    for record in candidates:
        if record['mode'] != matchup['mode'] or (day and record['date'] != day):
            continue
        phases = record['phases']
        if record['mode'] == 'ultimate':
            picked = [set(record['blind_picks'][side]) for side in teams]
        else:
            if [p['phase'] for p in phases] != ['首轮禁用', '首轮选用', '次轮禁用', '末轮选用']:
                continue
            picked = [set(phases[1][side] + phases[3][side]) for side in teams]
        if picked == rosters or picked == rosters[::-1]:
            matches.append((record, picked != rosters))
    if len(matches) != 1:
        reason = ('该赛日有多场相同选人，需要小局编号。' if matches else
                  '比赛日期、模式和双方选人未能对应到同一份阶段记录。')
        return {'status': 'unavailable', 'reason': reason}
    record, reversed_sides = matches[0]
    return {'status': 'verified', 'snapshot_id': snapshot['id'], 'sides_reversed': reversed_sides,
            **_check_roles(matchup, data_dir, snapshot, record, reversed_sides),
            **{key: record[key] for key in ('game_id', 'date', 'mode', 'blue_team', 'red_team', 'phases', 'source_url')},
            **({'blind_picks': record['blind_picks']} if record['mode'] == 'ultimate' else {})}


def self_test():
    def side(prefix):return [{'hero':prefix+str(i),'role':'未知'} for i in range(5)]
    g={'game_id':'g1','team_a_id':'a','team_b_id':'b','team_a_name':'A','team_b_name':'B','winner_team_id':'a','team_a_heroes':side('A'),'team_b_heroes':side('B')}
    doc={'games':[g]}
    assert query(doc,['A0','A1'])['wins']==1
    assert query(doc,['A0','B0'])['n']==0
    assert query(doc,['B0'],['A0'])['losses']==1
    assert query(doc,['missing'])['win_rate'] is None
    try:query({'games':[g,g]},['A0'])
    except ValueError:pass
    else:raise AssertionError('未拒绝重复小局')
    print('PASS：同队与对立区分、方向胜负、零样本和重复局')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input',nargs='?',type=Path)
    targets = parser.add_mutually_exclusive_group()
    targets.add_argument('--heroes', nargs='+', help='查询1至5个同队英雄，默认查最新普通征召阵容库')
    targets.add_argument('--game', help='按小局ID或腾讯battle_id查四阶段或巅峰盲选')
    parser.add_argument('--versus', nargs='+', default=[], help='限定对方阵容中的1至5名英雄')
    parser.add_argument('--snapshot', help='登记的快照ID，省略则取最新')
    cutoff = parser.add_mutually_exclusive_group()
    cutoff.add_argument('--before-date', help='组合查询只计此日期之前的普通局，格式YYYY-MM-DD')
    cutoff.add_argument('--before-game', help='组合查询只计较早日期及同日同系列较小局号的普通局')
    parser.add_argument('--output',type=Path)
    parser.add_argument('--self-test',action='store_true')
    args=parser.parse_args()
    if args.self_test:self_test();return
    if not args.heroes and not args.game:
        parser.error('需提供 --heroes 或 --game')
    timed = args.before_date is not None or args.before_game is not None
    if args.game and (args.versus or timed):
        parser.error('--versus、--before-date、--before-game 只用于组合查询')
    try:
        if args.input is not None and args.snapshot is None and not timed:
            document = json.loads(args.input.read_text(encoding='utf-8-sig'))
            data = game_phases(document, args.game) if args.game else query(document, args.heroes, args.versus)
        elif args.game:
            folder = ROOT / 'references/data'
            snapshot = select_snapshot(folder, args.snapshot)
            document = _registered_document(folder, snapshot, 'draft_phases', args.input)
            if document.get('snapshot_id') != snapshot['id'] or document.get('cutoff') != snapshot['last_completed_date']:
                raise ValueError('阶段资料与所选快照不符')
            data = game_phases(document, args.game)
        else:
            data = query_snapshot(args.heroes, args.versus, snapshot_id=args.snapshot,
                                  before_date=args.before_date, before_game=args.before_game, source=args.input)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    result=json.dumps(data,ensure_ascii=False,indent=2)+'\n'
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(result,encoding='utf8')
    else:print(result)


if __name__=='__main__':main()
