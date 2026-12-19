"""从同一届 KPL 年总的普通 BP 逐局复算教练选禁强度。"""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from datetime import date
from urllib.parse import parse_qs, urlparse
from itertools import groupby
import hashlib
import json
from pathlib import Path

from aggregate_games import hero_family, require, validate


VERSION_COACH = "kpl-bp-annual-coach-v1"
ROLES = ("对抗路", "打野", "中路", "发育路", "游走")
SIDES = ("blue", "red")
BAN_WEIGHT = Fraction(5, 4)
MIN_WIN_PICKS = 20
MIN_OPEN_GAMES = 10


def display_score(value):
    """只在最终展示时四舍五入到百分位。"""
    bounded = min(10, max(0, value))
    return int(100 * bounded + Fraction(1, 2)) / 100


def count_drafts(document):
    validate(document)
    require("KPL" in document["event"] and "年度总决赛" in document["event"],
            "评分输入须为同一届KPL年度总决赛")
    games = document["games"]
    require(games and all(g["mode"] == "draft" for g in games), "只接收年总普通BP快照")
    require(all(isinstance(g.get("series_id"), str) and type(g.get("game_number")) is int
                for g in games), "缺系列或局号，无法复原已用池")
    require(all(isinstance(g[s].get("bans"), list) for g in games for s in SIDES),
            "记录缺Ban，不能把未知当作放出")
    observed = {h for g in games for s in SIDES for h in g[s]["picks"] + g[s]["bans"]}
    counts = {h: Counter() for h in sorted(observed)}
    roles = defaultdict(Counter)
    last_pick = {}
    games = sorted(games, key=lambda g: (g["series_id"], g["game_number"]))
    for series, records in groupby(games, key=lambda g: g["series_id"]):
        used = {}
        for expected, game in enumerate(records, 1):
            require(game["game_number"] == expected, f"{series}系列普通局有缺口，已用池不全")
            teams = {game[s]["team"] for s in SIDES}
            if expected == 1:
                used = {team: set() for team in teams}
            require(teams == set(used), f"{series}队伍标识不一致")
            blue_used, red_used = (used[game[s]["team"]] for s in SIDES)
            unavailable = blue_used & red_used
            example = (game["date"], game["game_number"], game["source_url"], game["game_id"])
            for h in observed:
                if hero_family(h) not in unavailable:
                    counts[h]["eligible"] += 1

            for side, other in (("blue", "red"), ("red", "blue")):
                team = game[side]
                own_used, opposing_used = used[team["team"]], used[game[other]["team"]]
                positions = team.get("roles", {})
                require(isinstance(positions, dict) and set(positions) <= set(team["picks"]),
                        f"{game['game_id']}分路与选用名单不符")
                known = [r for r in positions.values() if r is not None]
                require(len(known) == len(set(known)) and set(known) <= set(ROLES),
                        f"{game['game_id']}分路冲突须先标未知")
                for h in team["bans"]:
                    family = hero_family(h)
                    counts[h]["bans"] += 1
                    counts[h]["blocked_bans"] += int(family not in unavailable)
                    counts[h]["effective_bans"] += int(family not in opposing_used)
                for h in team["picks"]:
                    require(hero_family(h) not in own_used,
                            f"{series}/{team['team']}/{h}系列内重复选用，需核实赛制")
                    won = int(game["winner"] == side)
                    counts[h]["all_picks"] += 1
                    counts[h]["all_wins"] += won
                    role = positions.get(h)
                    if role is None:
                        counts[h]["unknown_role_picks"] += 1
                    else:
                        roles[h, role]["picks"] += 1
                        roles[h, role]["wins"] += won
                        last_pick[h, role] = max(example, last_pick.get((h, role), example))
            # 先计完双方本局，再按实际队伍（可换边）消耗基础英雄。
            for side in SIDES:
                team = game[side]
                used[team["team"]].update(hero_family(h) for h in team["picks"])
    totals = {}
    for h, count in counts.items():
        totals[h] = {k: count[k] for k in ("all_picks", "all_wins", "bans", "eligible",
                     "effective_bans", "blocked_bans", "unknown_role_picks")}
        totals[h].update(bp_games=count["all_picks"] + count["bans"],
                         released=count["eligible"] - count["blocked_bans"])
    return totals, roles, last_pick


def _draft_terms(picks, total):
    share = Fraction(picks, total["all_picks"])
    bans = total["effective_bans"]
    ban_credit = BAN_WEIGHT * bans * share
    denominator = total["eligible"] + (BAN_WEIGHT - 1) * bans
    return share, ban_credit, denominator


def _win_adjustment(wins, picks, enabled):
    rate = Fraction(wins + 10, picks + 20) if enabled else None
    delta = (rate - Fraction(1, 2)) / 2 if enabled else Fraction(0)
    return rate, delta


def opportunity_check(row, games):
    """个人查分参照。排除双方已耗尽的局，再考察多一次可选但未被选禁。"""
    picks, eligible = row["picks"], row["eligible"]
    _, credit, denominator = _draft_terms(picks, row)
    _, delta = _win_adjustment(row["wins"], picks, row["win_eligible"])
    usage = Fraction(picks, eligible + 1)
    priority = (picks + credit) / (denominator + 1)
    adjusted = 6 + Fraction(3, 5) * usage + Fraction(17, 5) * priority + delta
    return dict(score=display_score(adjusted), exhausted=games - eligible,
                eligible_pick_rate=picks / eligible, ban_share=float(credit / (picks + credit)),
                appearance=float(usage), priority=float(priority))


def rate_position(total, role_counts, games, rank, pool_size):
    picks, wins = role_counts["picks"], role_counts["wins"]
    share, credit, denominator = _draft_terms(picks, total)
    priority = (picks + credit) / denominator
    pick_rate = Fraction(picks, games)
    open_rate = Fraction(picks, total["released"])  # 该分路至少实际入选过一局。
    rank_cutoff = (pool_size + 2) // 3
    win_eligible = picks >= MIN_WIN_PICKS and rank <= rank_cutoff
    adjusted_wr, delta = _win_adjustment(wins, picks, win_eligible)
    appearance_points = Fraction(3, 5) * pick_rate
    draft_points = Fraction(17, 5) * priority
    base_score = 6 + appearance_points + draft_points
    return {
        **total, "picks": picks, "wins": wins, "losses": picks - wins,
        "role_share": float(share), "pick_rate": float(pick_rate),
        "bp_rate": total["bp_games"] / games, "win_rate": wins / picks,
        "open_pick_rate": float(open_rate), "priority": float(priority),
        "appearance_points": float(appearance_points), "draft_points": float(draft_points),
        "base_score": float(base_score), "win_adjustment": float(delta),
        "smoothed_win_rate": float(adjusted_wr) if adjusted_wr is not None else None,
        "win_eligible": win_eligible, "role_rank": rank, "role_pool": pool_size,
        "rank_cutoff": rank_cutoff, "pick_score": display_score(6 + 4 * pick_rate),
        "score": display_score(base_score + delta),
        "open_score": display_score(6 + 4 * open_rate) if total["released"] >= MIN_OPEN_GAMES else None,
    }


def rate_document(document):
    totals, role_counts, last_pick = count_drafts(document)
    rows = []
    for role in ROLES:
        pool = [(h, c) for (h, position), c in role_counts.items() if position == role]
        pool.sort(key=lambda entry: (-entry[1]["picks"], entry[0]))
        for h, counts in pool:
            rank = 1 + sum(c["picks"] > counts["picks"] for _, c in pool)
            row = rate_position(totals[h], counts, len(document["games"]), rank, len(pool))
            played_on, _, url, game_id = last_pick[h, role]
            rows.append({"hero": h, "role": role, **row, "source_url": url, "source_game_id": game_id,
                         "source_game_date": played_on, "source_kind": source_kind(url)})
    return totals, rows


def source_kind(url):
    if url.startswith("https://prod.comp.smoba.qq.com/leaguesite/battle/open?battle_id="):
        return "official_battle"
    return "event_page"


def game_aliases(game):
    """只认逐局库已登记的编号及官方来源别名，不从日期猜赛程。"""
    aliases = {game['game_id']}
    for key in ('official_match_id', 'match_id'):
        if game.get(key) is not None:
            aliases.add(str(game[key]) + '-G' + str(game['game_number']))
    for key in ('official_battle_id', 'battle_id'):
        if game.get(key) is not None:
            aliases.add(str(game[key]))
    url = game.get('source_url', '')
    if source_kind(url) == 'official_battle':
        aliases.update(parse_qs(urlparse(url).query).get('battle_id', []))
    return aliases


def select_snapshot(data_dir, snapshot_id=None):
    manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8-sig"))
    latest = manifest["latest_snapshot"]
    if snapshot_id is None or snapshot_id == latest["id"]:
        return latest
    require(isinstance(snapshot_id, str), "统计快照ID须为字符串")
    snapshot = manifest.get("snapshot_registry", {}).get(snapshot_id, {}).get("snapshot")
    require(snapshot and snapshot["id"] == snapshot_id, "指定年总统计快照不存在")
    return snapshot


def played_before_game(game, target):
    """只计更早日期，或同日同系列中局号更小的完赛小局。"""
    return (game["date"] < target["date"] or
            (game["date"] == target["date"] and game["series_id"] == target["series_id"] and
             game["game_number"] < target["game_number"]))


def read_games(data_dir, snapshot, key):
    """先核登记摘要。数量相同也可能换过胜方、分路或禁用。"""
    path = (data_dir / snapshot[key]).resolve()
    require(path.is_relative_to(data_dir.resolve()) and path.is_file(), f"未找到快照的 {key} 文件")
    entries = json.loads((data_dir / 'manifest.json').read_bytes())['files']
    expected = [item for item in entries if item['file'] == snapshot[key]]
    raw = path.read_bytes()
    require(len(expected) == 1 and hashlib.sha256(raw).hexdigest() == expected[0]['sha256'],
            f"{key} 与所选快照校验值不符，请先核实数据来源")
    return json.loads(raw)


def matchup_ratings(matchup, skill_dir=None):
    """新预测自动截断。显式复算旧报告时保留原快照，不把别局的截止当成本局。"""
    from gap_calibration import MODEL, iso_date
    snapshot_id = matchup.get('statistics_snapshot')
    day, game = matchup.get('before_date'), matchup.get('before_game')
    require(day is None or game is None, 'before_date与before_game互斥')
    current = matchup.get('prediction_model') == MODEL
    if day is None and game is None and not current:
        return load_ratings(skill_dir, snapshot_id)
    meta = matchup.get('presentation', {})
    dates = {iso_date(d, '比赛日期') for d in (matchup.get('date'), meta.get('match_date'),
             meta.get('date'), matchup.get('prediction_as_of')) if d is not None}
    require(len(dates) <= 1, '真实比赛日期字段冲突')
    actual = next(iter(dates), None)
    if day is not None:
        iso_date(day, 'before_date')
    ident = matchup.get('game_id')
    # 无比赛身份的旧模拟输入只借用统计时点，不对十人归属作断言。
    if ident is not None or (game is not None and (current or actual)):
        root = Path(skill_dir) if skill_dir else Path(__file__).resolve().parents[1]
        folder = root / 'references/data'
        snap = select_snapshot(folder, snapshot_id)
        identity = ident if ident is not None else game
        require(isinstance(identity, str) and identity.strip(), '目标小局编号无效')
        hits = [g for k in ('draft_bp', 'ultimate_bp') for g in read_games(folder, snap, k)['games']
                if identity in game_aliases(g)]
        require(len(hits) == 1, '小局编号未在所选快照唯一登记，库外比赛请只提供真实日期和阵容')
        target = hits[0]
        require(game is None or isinstance(game, str) and game in game_aliases(target),
                'game_id 与 before_game 不是同一小局')
        require(actual is None or actual == target['date'], '小局编号与比赛日期冲突')
        actual = target['date']
        require(matchup.get('mode') == target['mode'], '目标小局模式不符')
        def matches(sides):
            for side, stored in zip(SIDES, sides):
                roles = matchup.get(side, {}).get('roles', {})
                team = target[stored]
                if not isinstance(roles, dict) or set(roles.values()) != set(team['picks']):
                    return False
                if any(team.get('roles', {}).get(h) not in (None, r) for r, h in roles.items()):
                    return False
            return True
        require(matches(SIDES) or matches(SIDES[::-1]), '目标小局的选人或已知分路与输入冲突')
        if day is None:
            game = target['game_id']
    require(not day or not actual or day <= actual, '赛前统计边界不能晚于比赛日')
    if game is None and day is None and actual:
        # 档外的实际比赛日不改变既有模拟报告的快照标记，但须隔离同日及未来记录。
        root = Path(skill_dir) if skill_dir else Path(__file__).resolve().parents[1]
        snap = select_snapshot(root / 'references/data', snapshot_id)
        if actual <= snap['last_completed_date']:
            day = actual
    return load_ratings(skill_dir, snapshot_id, day, game)


def series_sensitivity(document, rows):
    """每次整系列移除后复算。保留缺分次数，不能把未出场按零分处理。"""
    games = document['games']
    series = sorted({g['series_id'] for g in games})
    scores, adjusted = defaultdict(list), defaultdict(list)
    changed = Counter()
    gates = {(r['hero'], r['role']): r['win_eligible'] for r in rows}
    for sid in series:
        kept = [g for g in games if g['series_id'] != sid]
        if not kept:
            continue
        for r in rate_document({**document, 'games': kept})[1]:
            key = r['hero'], r['role']
            scores[key].append(r['score'])
            adjusted[key].append(opportunity_check(r, len(kept))['score'])
            changed[key] += r['win_eligible'] != gates[key]
    for row in rows:
        key = row['hero'], row['role']
        values = scores[key]
        check = opportunity_check(row, len(games))
        trial = adjusted[key]
        check.update(minimum=min(trial, default=None), maximum=max(trial, default=None),
                     max_change=round(max(abs(v-check['score']) for v in trial), 2) if trial else None)
        row['sensitivity'] = dict(opportunity=check, series=len(series), missing=len(series)-len(values),
            minimum=min(values, default=None), maximum=max(values, default=None),
            gate_changes=changed[key], low_sample=row['picks'] < 5,
            max_change=round(max(abs(v-row['score']) for v in values), 2) if values else None)


def load_ratings(skill_dir=None, snapshot_id=None, before_date=None, before_game=None, *, stability=False):
    require(before_date is None or before_game is None, 'before_date与before_game互斥')
    if before_game is not None:
        require(isinstance(before_game, str) and bool(before_game.strip()), 'before_game须为库中精确小局编号或官方别名')
    if before_date is not None:
        try:
            require(isinstance(before_date, str) and date.fromisoformat(before_date).isoformat() == before_date,
                    'before_date须为YYYY-MM-DD有效日期')
        except (TypeError, ValueError):
            raise ValueError('before_date须为YYYY-MM-DD有效日期') from None
    root = Path(skill_dir) if skill_dir is not None else Path(__file__).resolve().parents[1]
    data_dir = (root / "references/data").resolve()
    snapshot = select_snapshot(data_dir, snapshot_id)
    raw = read_games(data_dir, snapshot, 'draft_bp')
    games = raw["games"]
    require(raw.get("coverage_complete") is True and raw.get("mode_filter") in (None, "draft"),
            "需要覆盖已完赛系列的普通BP快照")
    require(len(games) == snapshot["draft_games"] and len({g["series_id"] for g in games}) == snapshot["series"],
            "普通局或系列数与快照不一致")
    cutoff = snapshot["last_completed_date"]
    require(games and max(g["date"] for g in games) <= cutoff and raw["last_completed_date"] == cutoff,
            "逐局日期与快照截止不符")
    scope = {}
    ultimate_count = snapshot['ultimate_games']
    source_games = games
    if before_date is not None or before_game is not None:
        ultimate_raw = read_games(data_dir, snapshot, 'ultimate_bp')
        ultimate_games = ultimate_raw['games']
        require(len(ultimate_games) == snapshot['ultimate_games'] and
                all(g['mode'] == 'ultimate' and g['date'] <= cutoff for g in ultimate_games), '巅峰源与选定快照不符')
        if before_game is not None:
            targets = [g for g in source_games + ultimate_games if before_game in game_aliases(g)]
            require(len(targets) == 1, '目标小局未在所选源快照唯一登记，不猜测目标')
            target = targets[0]
            require(type(target.get('game_number')) is int and isinstance(target.get('series_id'),str),
                    '目标小局缺可靠系列或局号')
            def in_scope(game):
                return played_before_game(game, target)
            scope = {'before_game': target['game_id'], 'before_game_date': target['date'],
                     'before_game_number': target['game_number'], 'before_game_series_id': target['series_id'],
                     'effective_scope': 'strictly_before_game_same_series',
                     'scope_id': snapshot['id'] + '/before-game-' + target['game_id']}
        else:
            def in_scope(game):
                return game['date'] < before_date
            scope = {'before_date': before_date, 'effective_scope': 'strictly_before_date',
                     'scope_id': snapshot['id'] + '/before-' + before_date}
        games = [g for g in games if in_scope(g)]
        require(games, '目标时点之前没有历史普通局，不能回退到完整快照')
        selected_ultimate = [g for g in ultimate_games if in_scope(g)]
        ultimate_count = len(selected_ultimate)
        cutoff = max(g['date'] for g in games + selected_ultimate)
        scope.update(source_snapshot_id=snapshot['id'], source_cutoff=snapshot['last_completed_date'])
        raw = {**raw, 'games': games, 'last_completed_date': cutoff}
    totals, rows = rate_document(raw)
    if stability:
        series_sensitivity(raw, rows)
    evidence = raw.get("coverage_evidence_urls") or [raw["coverage_evidence_url"]]
    if before_date is not None or before_game is not None:
        game_urls = {g['source_url'] for g in source_games + ultimate_games}
        evidence = [url for url in evidence if url not in game_urls and '/battle' not in url and 'battle_id=' not in url]
    sources = [{"title": "年总官方赛程" if "/leaguesite/matches/" in url else "年总赛事资料", "url": url}
               for url in dict.fromkeys(evidence)]
    last_game = max(games, key=lambda g: (g["date"], g["game_number"]))
    if last_game["source_url"] not in evidence:
        url = last_game["source_url"]
        title = "样本中的普通局 · 腾讯逐局记录" if source_kind(url) == "official_battle" else "普通局所在的赛事页面"
        sources.append({"title": title, "url": url})
    return {"method": VERSION_COACH, "snapshot_id": snapshot["id"], "cutoff": cutoff,
            "games": len(games), "series": len({g["series_id"] for g in games}), "ultimate_games": ultimate_count, **scope,
            "patch": snapshot.get("patch"), "sources": sources, "hero_totals": totals, "heroes": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hero", help="查询一个英雄，省略则输出当期全部有记录的英雄")
    parser.add_argument("--role", choices=ROLES)
    parser.add_argument("--snapshot", help="登记的快照ID，省略则取最新")
    parser.add_argument("--before-date", help="赛前统计：仅使用此日期之前的比赛，格式YYYY-MM-DD")
    parser.add_argument("--before-game", help="仅用已登记目标小局开打前：较早日期及同日同系列较小局号")
    parser.add_argument("--no-peak1000", action="store_true", help="显式关闭低样本千强独立旁证")
    parser.add_argument("--stability", action="store_true", help="给出可选机会校正分、整系列移除范围、缺分和胜率门槛变化")
    args = parser.parse_args()
    result = load_ratings(snapshot_id=args.snapshot, before_date=args.before_date, before_game=args.before_game,
                          stability=args.stability)
    selected = [r for r in result['heroes'] if (not args.hero or r['hero'] == args.hero)
                and (not args.role or r['role'] == args.role)]
    if args.hero and args.role:
        from report_provenance import annual_hero_context
        selected = [annual_hero_context(result, args.hero, args.role, use_peak1000=not args.no_peak1000)]
    elif args.hero:
        from report_provenance import annual_hero_context
        selected = [annual_hero_context(result, args.hero, r['role'], use_peak1000=not args.no_peak1000)
                    for r in selected]
    for row in selected:
        peak_url = row.get('peak_statistics', {}).get('source_url')
        if peak_url and not any(source['url'] == peak_url for source in result['sources']):
            result['sources'].append({'title': '低样本千强独立旁证（候选分路筛选，不代入年总主分）', 'url': peak_url})
    result['heroes'] = selected
    if args.hero:
        result['hero_totals'] = {args.hero: result['hero_totals'].get(args.hero)}
    if not selected or all(row.get('score') is None for row in selected):
        result.update(score=None, note='没有已确认的该位置选用记录，保留全英雄原数，分路强度待核。')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
