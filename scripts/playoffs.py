"""2026 年总淘汰赛普通局逐场回放。默认实战方向，--paired 可复算同路对照。"""
import argparse
import json
from pathlib import Path

from aggregate_games import hero_family, require
from playoff_context import dataset, replay_context, track_context
from annual_coach_strength import (ROLES, SIDES, game_aliases, played_before_game,
                                   read_games, select_snapshot, rate_document, series_sensitivity)

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = '2026-11-09-source-through-2026-11-08'


def source(path=None):
    if path is None:
        folder = ROOT / 'references/data'
        doc = read_games(folder, select_snapshot(folder, SNAPSHOT), 'draft_bp')
        return [g for g in doc['games'] if g['stage'].startswith('淘汰赛')]
    return dataset(path)


def playoff_comparison(target, history):
    """只看季后赛时，双方同路均有历史才比较。无可比对位就待评。"""
    require(target['date'].startswith('2026-') and all(g['date'].startswith('2026-') and g['mode']=='draft' and g['stage'].startswith('淘汰赛') and
                played_before_game(g,target) for g in history), '须为本届较早的淘汰赛普通局')
    number=target['game_number']
    require(type(number) is int and 1 <= number <= 6 and target['mode']=='draft', '仅支持普通征召 G1–G6')
    teams=[target[s]['team'] for s in SIDES]
    positions=[{r:h for h,r in target[s]['roles'].items()} for s in SIDES]
    require(all(set(team)==set(ROLES) for team in positions) and
            len({hero_family(h) for team in positions for h in team.values()})==10,
            '仅接受无重复且有完整五路的普通局阵容')
    rows=rate_document({'event':'2026 KPL年度总决赛','games':history})[1] if history else []
    table={(r['hero'],r['role']):r['score'] for r in rows}
    pairs, unavailable = {}, []
    for role in ROLES:
        pair=[table.get((side[role],role)) for side in positions]
        if None in pair:
            unavailable.append(role)
        else:
            pairs[role]=pair
    blue=sum(a for a,b in pairs.values())
    red=sum(b for a,b in pairs.values())
    p=blue/(blue+red) if pairs else None
    side=None if p is None or abs(p-.5)<1e-12 else ('blue' if p>.5 else 'red')
    return dict(version='playoffs-2026-paired-v1',game_id=target['game_id'],date=target['date'],
                teams=teams,background_games=len(history),pairs=pairs,omitted_roles=unavailable,
                blue=p,red=None if p is None else 1-p,favored_side=side,
                note='只用此前季后赛普通局。双方该路均有样本才比较。分数占比未经校准，不改年总主分。')


def project(game):
    """限制预测输入，当前局只取编号、时间和双方阵容，不传胜方。"""
    target = {k:game[k] for k in ('game_id','game_number','date','mode','series_id')}
    for s in SIDES:
        target[s] = {k:game[s][k] for k in ('team','roles')}
    return target


def stability_check(target, history, prediction):
    """排除一个已纳入的系列，核对方向与证据覆盖，不看本场标签。"""
    changes=[]
    series=sorted({g['series_id'] for g in history})
    for series_id in series:
        subset=[g for g in history if g['series_id']!=series_id]
        trial=playoff_comparison(target,subset)
        if trial['favored_side']!=prediction['favored_side']:
            changes.append(dict(removed_series=series_id,favored_side=trial['favored_side'],
                                omitted_roles=trial['omitted_roles']))
    return dict(series=len(series),changes=changes)


def replay(game_id, path=None, *, stability=False):
    games = dataset(path)
    hits = [g for g in games if game_id in game_aliases(g)]
    require(len(hits)==1, '只支持已登记的普通淘汰赛小局')
    target = project(hits[0])
    history=[g for g in games if played_before_game(g,target)]
    result=playoff_comparison(target, history)
    if stability:
        result['sensitivity']=stability_check(target,history,result)
    return result


def summarize(rows):
    decided = [r for r in rows if r['favored_side'] is not None]
    hits = sum(r['hit'] for r in decided)
    errors = [(r['blue']-int(r['winner']=='blue'))**2 for r in rows if r['blue'] is not None]
    return dict(games=len(rows),decided=len(decided),hits=hits,undecided=len(rows)-len(decided),
                hit_rate=hits/len(decided) if decided else None,all_rate=hits/len(rows) if rows else None,
                brier=sum(errors)/len(errors) if errors else None,probability_rows=len(errors),
                reaches_70_percent=bool(rows) and 10*hits>=7*len(rows))


def track(path):
    games=dataset(path)
    require(len(games)==79 and len({g['series_id'] for g in games})==14, '需要本届完整季后赛测试文件')
    predictions=[]
    for game in games:
        target=project(game)
        history=[g for g in games if played_before_game(g,target)]
        predictions.append(playoff_comparison(target,history))
    for row,game in zip(predictions,games):
        side=row['favored_side']
        row.update(winner=game['winner'],hit=side==game['winner'] if side else None,
                   source_url=game['source_url'])
    early=[r for r in predictions if r['date']<'2026-11-06']
    late=[r for r in predictions if r['date']>='2026-11-06']
    require((len(early),len(late))==(57,22),'开发和后段样本数不符')
    return dict(all_games=summarize(predictions),early=summarize(early),late=summarize(late),
                final=summarize([r for r in late if r['date']=='2026-11-14']),games=predictions)


def individual(path, *, before_game=None, hero=None, role=None):
    games = dataset(path)
    scope = {}
    if before_game is not None:
        targets = [g for g in games if before_game in game_aliases(g)]
        require(len(targets) == 1, '须唯一定位本届淘汰赛普通局，不能回退到赛后数据')
        target = targets[0]
        games = [g for g in games if played_before_game(g, target)]
        require(games, '本局之前没有季后赛普通局，英雄分待核')
        scope['before_game'] = target['game_id']
    doc = dict(event='2026 KPL年度总决赛', games=games)
    totals, rows = rate_document(doc)
    series_sensitivity(doc, rows)
    if hero is not None:
        rows = [r for r in rows if r['hero'] == hero]
        totals = {hero: totals.get(hero)}
    if role is not None:
        rows = [r for r in rows if r['role'] == role]
    if not rows:
        scope.update(score=None, note='没有符合条件的历史分路选用，保留全路原数，不补分。')
    return dict(scope='季后赛普通局，独立于整届主榜', games=len(games), heroes=rows,
                hero_totals=totals, **scope)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    arg=parser.add_mutually_exclusive_group(required=True)
    arg.add_argument('--game', help='已登记的淘汰赛普通局编号')
    arg.add_argument('--track', action='store_true', help='复算全部 79 局，按全体判定 70% 目标')
    arg.add_argument('--individual', action='store_true', help='逐系列移除，核查英雄个人波动')
    parser.add_argument('--before-game', help='个人查分只用本届淘汰赛中早于此小局的记录')
    parser.add_argument('--hero', help='只看指定英雄，先全量计算再筛选')
    parser.add_argument('--role', choices=ROLES, help='只看指定分路')
    parser.add_argument('--data', type=Path, help='本轮独立核对的 2026年总季后赛.json')
    parser.add_argument('--stability', action='store_true', help='查看单局逐系列留一复算的方向变化')
    parser.add_argument('--paired', action='store_true', help='改用旧版五路成对比较')
    args=parser.parse_args()
    if not args.individual and any(x is not None for x in (args.before_game, args.hero, args.role)):
        parser.error('--before-game、--hero 和 --role 仅用于 --individual')
    if args.stability and not args.game:
        parser.error('--stability 只配合 --game。个体复算已包含波动范围')
    if args.paired and args.individual:
        parser.error("--paired 仅用于 --game 或 --track")
    try:
        if args.individual:
            result=individual(args.data, before_game=args.before_game, hero=args.hero, role=args.role)
        elif args.paired:
            result=track(args.data) if args.track else replay(args.game,args.data,stability=args.stability)
        elif args.track:
            result=track_context(dataset(args.data))
        else:
            result=replay_context(args.game,dataset(args.data),args.stability)
    except (ValueError,OSError,KeyError,TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result,ensure_ascii=False,indent=2))
