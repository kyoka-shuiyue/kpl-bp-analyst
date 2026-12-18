"""只用目标局已确认的 BP 和同届先前赛果，回放淘汰阶段的实战方向。"""
import gzip
import hashlib
import json
from pathlib import Path
from itertools import combinations, groupby

from aggregate_games import hero_family, require, validate
from annual_coach_strength import ROLES, SIDES, game_aliases, played_before_game, rate_document

VERSION = 'playoffs-2026-context-v2'
DATA = Path(__file__).resolve().parents[1] / 'references/playoffs-2026.json.gz'
DIGEST = 'dfcf57d874b0842e19a251b3ad3ac34bbc2b7ed98e0bb83fafea52ca8771c2a7'
LEGACY = '3dfc59495552b5214ad50da171cd8adde455778a2b2183589782f77004017f7b'
WINDOWS = (('blue', 1), ('red', 2), ('blue', 2), ('red', 1),
           ('red', 1), ('blue', 2), ('red', 1))
NOTICE = '用同批已知赛果探索选型，分路按战报登记。仅为历史回放方向，不是盲测或概率。'


def dataset(path=None):
    doc = json.loads(gzip.decompress(DATA.read_bytes()) if path is None else Path(path).read_bytes())
    raw = json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()
    digest = hashlib.sha256(raw).hexdigest()
    if digest == LEGACY and path is not None:
        # 旧文件没有选人轮次。只有经摘要确认逐局内容相同才允许补齐。
        enriched = dataset()
        stripped = [{k:v for k,v in g.items() if k not in ('pick_windows', 'official_match_id')}
                    for g in enriched]
        require(stripped == doc['games'], '旧数据与本届逐局档不符')
        return enriched
    require(digest == DIGEST, '请使用已核对的 2026 年总季后赛 79 局复测数据')
    validate(doc)
    return doc['games']


def draft(game):
    """白名单仅保留身份、赛制、阵容与七个选人窗口。"""
    x = {k:game[k] for k in ('game_id','series_id','date','game_number','stage','mode')}
    x['pick_windows'] = [list(win) for win in game['pick_windows']]
    for side in SIDES:
        x[side] = dict(team=game[side]['team'],roles=dict(game[side]['roles']))
    return x


def check_draft(target):
    require('winner' not in target and target['mode']=='draft'
            and target['stage'].startswith('淘汰赛') and target['date'].startswith('2026-')
            and type(target['game_number']) is int and 1 <= target['game_number'] <= 6,
            '只接受未传入赛果的本届普通淘汰赛阵容')
    require(target['blue']['team'] != target['red']['team'], '队名重复')
    windows = target['pick_windows']
    require(len(windows)==7, '需提供七个选人窗口，不使用球员展示顺序')
    order = {}
    for i, ((side, count), picks) in enumerate(zip(WINDOWS,windows), 1):
        require(isinstance(picks,list) and len(picks)==count
                and all(h in target[side]['roles'] for h in picks), '选人轮次或阵营不符')
        order.update({h:i for h in picks})
    require(len({hero_family(h) for h in order})==10, '英雄重复或缺失')
    positions = [{r:h for h,r in target[s]['roles'].items()} for s in SIDES]
    require(all(len(target[s]['roles'])==5 for s in SIDES)
            and all(set(r)==set(ROLES) for r in positions), '实际五路必须完整且无冲突')
    return positions, order


def direction(units):
    return 'blue' if units > 0 else ('red' if units < 0 else None)


def forecast(target, history):
    sides, order = check_draft(target)
    require(all(g['date'].startswith('2026-') and g['mode']=='draft'
                and g['stage'].startswith('淘汰赛') and played_before_game(g,target)
                for g in history), '不得使用目标局、后续局或其他阶段')
    prior = sorted((g for g in history if g['series_id']==target['series_id']),
                   key=lambda g:g['game_number'])
    teams = [target[s]['team'] for s in SIDES]
    require([g['game_number'] for g in prior]==list(range(1,target['game_number']))
            and all({g[s]['team'] for s in SIDES}==set(teams)
                    and g['date']==target['date'] for g in prior), '同系列前局不全或队伍冲突')
    used = {t:set() for t in teams}
    for g in prior:
        for s in SIDES:
            used[g[s]['team']].update(map(hero_family,g[s]['roles']))
    reused = []
    for i, side in enumerate(SIDES):
        picks = target[side]['roles']
        require(not used[teams[i]].intersection(map(hero_family,picks)), '本队已用过该基础英雄')
        reused.append(sorted(h for h in picks if hero_family(h) in used[teams[1-i]]))

    swap = response = 0
    if prior:
        previous = prior[-1]
        swap = 1 if previous['blue']['team'] != teams[0] else -1
        previous_winner = previous[previous['winner']]['team']
        response = 1 if previous_winner == teams[1] else -1
    farm = [order[r['发育路']] for r in sides]
    rows = rate_document(dict(event='2026 KPL年度总决赛',games=history))[1] if history else []
    mids = {r['hero']:r['score'] for r in rows if r['role']=='中路'}
    scores = [mids.get(r['中路']) for r in sides]
    mid_gap = 0 if None in scores else round(scores[0]*100)-round(scores[1]*100)
    # 均为百分之一单位，避免二进制浮点误差把持平局变为有倾向。
    terms = dict(switch=swap*100, cross_pool=(len(reused[0])-len(reused[1]))*100,
                 farm_order=100 if farm[0]>farm[1] else -100, mid_gap=mid_gap, response=response*100)
    total = sum(terms.values())
    return dict(version=VERSION, game_id=target['game_id'], date=target['date'], teams=teams,
                background_games=len(history), components_100=terms, margin_100=total,
                reused=reused, farm_windows=farm, mid_scores=scores,
                favored_side=direction(total), tie_blue_side=direction(total) or 'blue')


def summary(rows):
    n = len(rows)
    hit = sum(r['hit'] for r in rows)
    extra = sum(r['tie_blue_side']==r['winner'] for r in rows)
    ties = sum(r['favored_side'] is None for r in rows)
    return dict(games=n, hits=hit, misses=n-hit-ties, undecided=ties, all_rate=hit/n,
                tie_blue_hits=extra, tie_blue_rate=extra/n)


def selection_control(rows):
    """按系列前推，复核从五项子集中选型的影响。此前未见系列时固定猜蓝。"""
    keys = tuple(rows[0]['components_100'])
    options = [c for n in range(6) for c in combinations(keys,n)]
    tally = dict.fromkeys(options,0)
    count = 0
    rounds = []
    def choose(row, active):
        return direction(sum(row['components_100'][k] for k in active)) or 'blue'
    for day, batch in groupby(rows, key=lambda row:row['date']):
        group = list(batch)
        chosen = max(options,key=tally.get)
        calls = [choose(row,chosen) for row in group]
        hits = sum(side==row['winner'] for side,row in zip(calls,group))
        rounds.append(dict(date=day, active=list(chosen), games=len(group), hits=hits))
        count += hits
        for opt in options:
            tally[opt] += sum(choose(row,opt)==row['winner'] for row in group)
    return dict(hits=count, games=len(rows), rate=count/len(rows), rounds=rounds,
                note='各系列开始前只按此前命中挑选五项子集，持平选蓝。候选范围仍来自已知样本。')


def track_context(games):
    require(len(games)==79 and len({g['game_id'] for g in games})==79 and
            len({g['series_id'] for g in games})==14, '达标判断只接受完整 79 个普通局')
    require(len({g['date'] for g in games})==14 and len({(g['date'],g['series_id']) for g in games})==14,
            '本届淘汰阶段每个比赛日一个系列')
    predictions = []
    for i,g in enumerate(games):
        # 此函数仅接触本局之前的数据。先全部预测，再比对标签。
        predictions.append(forecast(draft(g),games[:i]))
    for row,game in zip(predictions,games):
        row.update(winner=game['winner'],hit=row['favored_side']==game['winner'],
                   source_url=game['source_url'])
    all_games = summary(predictions)
    return dict(version=VERSION, notice=NOTICE, all_games=all_games, minimum_hits=56,
                reaches_70_percent=all_games['hits']>=56, early=summary(predictions[:57]),
                late=summary(predictions[57:]), final=summary(predictions[-6:]),
                selection_control=selection_control(predictions), games=predictions)


def replay_context(game_id, games, stability=False):
    hits = [g for g in games if game_id in game_aliases(g)]
    require(len(hits)==1, '只支持已登记的普通淘汰赛小局')
    target = draft(hits[0])
    history = [g for g in games if played_before_game(g,target)]
    result = forecast(target,history)
    result['notice'] = NOTICE
    if stability:
        changes = []
        # 该局所在系列的前局是还原用池、阵营的必要条件，不可删除。
        earlier = sorted({g['series_id'] for g in history}-{target['series_id']})
        for sid in earlier:
            test = forecast(target,[g for g in history if g['series_id']!=sid])
            if test['favored_side'] != result['favored_side']:
                changes.append(dict(removed_series=sid,favored_side=test['favored_side']))
        sensitive = [k for k,v in result['components_100'].items()
                     if direction(result['margin_100']-v)!=result['favored_side']]
        result['sensitivity'] = dict(completed_series=len(earlier), changes=changes,
                                     changes_without_factor=sensitive)
    return result
