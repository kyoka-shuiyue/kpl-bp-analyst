#!/usr/bin/env python3
"""聚合已核验的KPL逐局记录；标准库实现，不抓取网络或预测BP。"""
import argparse
from collections import Counter, defaultdict
from datetime import date
from itertools import combinations
import json
import math
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def hero_family(name):
    return "元流之子" if name.startswith("元流之子") else name


def interval(wins, total):
    if not total:
        return None
    z = 1.959963984540054
    p = wins / total
    scale = 1 + z * z / total
    mid = (p + z * z / (2 * total)) / scale
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / scale
    return [round(max(0, mid - half), 6), round(min(1, mid + half), 6)]


def rate(count, denominator):
    return round(count / denominator, 6) if denominator else None


def validate(document):
    require(isinstance(document, dict), "根节点必须为对象")
    require(isinstance(document.get("event"), str) and document["event"].strip(), "缺少赛事名")
    require(isinstance(document.get("games"), list), "games必须为列表")
    cutoff = date.fromisoformat(document["retrieved_at"]) if document.get("retrieved_at") else None
    seen, logical_seen = set(), set()
    for index, game in enumerate(document["games"]):
        label = f"games[{index}]"
        require(isinstance(game, dict), f"{label}:小局必须为对象")
        gid = game.get("game_id")
        require(isinstance(gid, str) and gid.strip(), f"{label}:缺少源小局ID")
        require(gid not in seen, f"重复小局ID:{gid}")
        seen.add(gid)
        if game.get("series_id") is not None and game.get("game_number") is not None:
            logical = (game["series_id"], game["game_number"])
            require(logical not in logical_seen, f"重复系列局号:{logical}")
            logical_seen.add(logical)
        day = date.fromisoformat(game["date"])
        require(cutoff is None or day <= cutoff, f"{gid}:比赛日期晚于采集日期")
        require(game.get("mode") in {"draft", "ultimate"}, f"{gid}:mode只能是draft或ultimate")
        require(game.get("winner") in {"blue", "red"}, f"{gid}:缺少真实胜方边色")
        require(isinstance(game.get("source_url"), str) and game["source_url"].startswith(("https://", "http://")), f"{gid}:缺少公开来源URL")
        all_picks, all_bans = [], []
        for side in ("blue", "red"):
            team = game.get(side)
            require(isinstance(team, dict), f"{gid}:缺少{side}队伍对象")
            require(isinstance(team.get("team"), str) and team["team"].strip(), f"{gid}:缺少{side}队名")
            picks = team.get("picks")
            require(isinstance(picks, list) and len(picks) == 5, f"{gid}:{side}必须为完整五英雄")
            require(all(isinstance(h, str) and h.strip() for h in picks), f"{gid}:英雄名不能为空")
            require(len({hero_family(h) for h in picks}) == 5, f"{gid}:{side}重复英雄或多职业家族")
            all_picks.extend(picks)
            bans = team.get("bans")
            require(bans is None or (isinstance(bans, list) and all(isinstance(h, str) and h.strip() for h in bans)), f"{gid}:bans须为null或英雄列表")
            if bans is not None:
                all_bans.extend(bans)
            if game["mode"] == "ultimate":
                require(bans in (None, []), f"{gid}:巅峰不能有Ban")
        require(game["blue"]["team"] != game["red"]["team"], f"{gid}:双方队名相同")
        if game["mode"] == "draft":
            require(len({hero_family(h) for h in all_picks}) == 10, f"{gid}:普通征召出现镜像或重复多职业家族")
            require(len(all_bans) == len(set(all_bans)), f"{gid}:重复Ban")
            require(not (set(all_picks) & set(all_bans)), f"{gid}:同一职业英雄既Ban又Pick")


def aggregate(document, include_ultimate=False, patch=None, split=True):
    validate(document)
    games = [g for g in document["games"] if (include_ultimate or g["mode"] == "draft") and (patch is None or g.get("patch") == patch)]
    total = len(games)
    hero_counts = defaultdict(Counter)
    hero_games, ban_games, bp_games = Counter(), Counter(), Counter()
    combos = {size: defaultdict(lambda: {"counts": Counter(), "teams": Counter(), "opponents": Counter(), "games": []}) for size in (2, 3, 5)}
    known_bans, warnings = 0, []
    for game in games:
        observed = set(game["blue"]["picks"] + game["red"]["picks"])
        hero_games.update(observed)
        full_ban = game["mode"] == "draft" and all(game[s].get("bans") is not None for s in ("blue", "red"))
        if full_ban:
            known_bans += 1
            banned = set(game["blue"]["bans"] + game["red"]["bans"])
            ban_games.update(banned)
            bp_games.update(banned | observed)
            if len(banned) != 10:
                warnings.append(f"{game['game_id']}:已知Ban为{len(banned)}个，请确认适用规则和记录完整性")
        for side, other in (("blue", "red"), ("red", "blue")):
            winner = game["winner"] == side
            picks = game[side]["picks"]
            for hero in picks:
                counts = hero_counts[hero]
                counts["picks"] += 1
                counts["wins" if winner else "losses"] += 1
                counts[f"{side}_picks"] += 1
                counts[f"{side}_wins"] += int(winner)
            for size in combos:
                for heroes in combinations(sorted(picks), size):
                    row = combos[size][heroes]
                    row["counts"]["appearances"] += 1
                    row["counts"]["wins" if winner else "losses"] += 1
                    row["teams"][game[side]["team"]] += 1
                    row["opponents"][game[other]["team"]] += 1
                    row["games"].append({"game_id": game["game_id"], "side": side, "won": winner, "source_url": game["source_url"]})
    require(sum(x["picks"] for x in hero_counts.values()) == 10 * total, "选取总数不等于10N")
    require(sum(x["wins"] for x in hero_counts.values()) == 5 * total, "胜方英雄总数不等于5N")
    names = set(hero_counts) | set(ban_games) | set(document.get("heroes", []))
    heroes = []
    for name in names:
        c = hero_counts[name]
        require(c["wins"] + c["losses"] == c["picks"], f"{name}:W+L不等于P")
        heroes.append({"hero": name, "picks": c["picks"], "wins": c["wins"], "losses": c["losses"],
                       "observed_status": "picked_in_sample" if c["picks"] else "not_picked_in_sample",
                       "appearance_games": hero_games[name], "appearance_game_rate": rate(hero_games[name], total),
                       "pick_count_per_game": rate(c["picks"], total), "slot_share": rate(c["picks"], 10 * total),
                       "win_rate": rate(c["wins"], c["picks"]), "descriptive_wilson_95": interval(c["wins"], c["picks"]),
                       "ban_games": ban_games[name] if known_bans else None, "ban_rate_known_games": rate(ban_games[name], known_bans),
                       "bp_game_rate_known_ban_games": rate(bp_games[name], known_bans),
                       "blue_picks": c["blue_picks"], "blue_wins": c["blue_wins"],
                       "red_picks": c["red_picks"], "red_wins": c["red_wins"]})
    heroes.sort(key=lambda x: (-x["picks"], x["hero"]))
    combo_rows = {}
    for size, rows in combos.items():
        out = []
        for names_tuple, row in rows.items():
            c = row["counts"]
            distinct_games = len({x["game_id"] for x in row["games"]})
            out.append({"heroes": list(names_tuple), "team_side_appearances": c["appearances"],
                        "appearance_games": distinct_games, "appearance_game_rate": rate(distinct_games, total),
                        "wins": c["wins"], "losses": c["losses"], "win_rate": rate(c["wins"], c["appearances"]),
                        "descriptive_wilson_95": interval(c["wins"], c["appearances"]),
                        "teams": dict(row["teams"]), "opponents": dict(row["opponents"]), "games": row["games"]})
        out.sort(key=lambda x: (-x["team_side_appearances"], x["heroes"]))
        combo_rows[str(size)] = out
    source_count_match = (document.get("coverage_complete") is True and type(document.get("expected_games")) is int
                          and document["expected_games"] == len(document["games"]) and bool(document.get("coverage_evidence_url")))
    if not source_count_match:
        warnings.append("未通过独立赛程数量与覆盖来源声明匹配；只代表输入样本，零次不能声称本赛事零出场")
    patches = sorted({g.get("patch") or "unknown" for g in games})
    if "unknown" in patches:
        warnings.append("包含比赛服版本未知记录，不能作为已核验当版趋势")
    if len(patches) > 1:
        warnings.append("包含多版本，主表是附加汇总；优先使用patch_slices分层")
    if any(g["mode"] == "ultimate" for g in games):
        warnings.append("含巅峰盲选和镜像；pick次数/小局可能不同于出场小局占比，Ban/BP率只用Ban已知征召局")
    result = {"event": document["event"], "retrieved_at": document.get("retrieved_at"),
              "last_game_date": max((g["date"] for g in games), default=None),
              "coverage_status": "source_claim_count_matched" if source_count_match else "partial_or_unverified",
              "coverage_evidence_url": document.get("coverage_evidence_url"),
              "counts": {"input_games": len(document["games"]), "included_games": total,
                         "excluded_ultimate_games": sum(g["mode"] == "ultimate" for g in document["games"]) if not include_ultimate else 0,
                         "known_ban_draft_games": known_bans, "hero_picks": 10 * total, "winning_picks": 5 * total},
              "patches": patches, "warnings": warnings, "heroes": heroes, "combinations": combo_rows,
              "sources": sorted({g["source_url"] for g in games}),
              "interval_note": "描述性Wilson区间，未调整同系列依赖、队伍/对手混杂；不是下一场获胜概率"}
    if split:
        result["patch_slices"] = {}
        for version in patches:
            sliced = dict(document)
            sliced["games"] = [g for g in games if (g.get("patch") or "unknown") == version]
            sliced["coverage_complete"] = False
            result["patch_slices"][version] = aggregate(sliced, include_ultimate, split=False)
    return result


def self_test():
    import copy
    base = {"event": "合成测试，不是赛事事实", "retrieved_at": "2026-10-11", "heroes": ["未观察英雄"],
            "games": [{"game_id": "test1", "series_id": "series1", "game_number": 1, "date": "2026-10-10", "patch": "test", "mode": "draft", "winner": "blue", "source_url": "https://example.com/test1", "blue": {"team": "A", "picks": list("abcde"), "bans": None}, "red": {"team": "B", "picks": list("fghij"), "bans": None}}]}
    result = aggregate(base)
    assert result["counts"]["hero_picks"] == 10
    assert sum(x["wins"] for x in result["heroes"]) == 5
    absent = next(x for x in result["heroes"] if x["hero"] == "未观察英雄")
    assert absent["win_rate"] is None and absent["ban_rate_known_games"] is None
    assert len(result["combinations"]["2"]) == 20 and len(result["combinations"]["3"]) == 20
    assert len(result["combinations"]["5"]) == 2
    mirror = copy.deepcopy(base)
    mirror["games"][0]["mode"] = "ultimate"
    mirror["games"][0]["red"]["picks"] = list("abcde")
    assert aggregate(mirror)["counts"]["included_games"] == 0
    report = aggregate(mirror, True)
    hero = next(x for x in report["heroes"] if x["hero"] == "a")
    assert hero["picks"] == 2 and hero["wins"] == 1 and hero["appearance_game_rate"] == 1
    assert hero["pick_count_per_game"] == 2 and hero["win_rate"] == .5
    banned = copy.deepcopy(base)
    banned["games"][0]["blue"]["bans"] = ["x"]
    banned["games"][0]["red"]["bans"] = []
    assert aggregate(banned)["counts"]["known_ban_draft_games"] == 1
    second = copy.deepcopy(base["games"][0])
    second.update(game_id="test2", game_number=2, patch="test2", winner="red")
    mixed = copy.deepcopy(base)
    mixed["games"].append(second)
    assert len(aggregate(mixed)["patch_slices"]) == 2
    assert aggregate(mixed, patch="test2")["counts"]["included_games"] == 1
    for kind in ("duplicate", "missing_pick", "wrong_winner", "mirror_draft", "future", "multi_role"):
        invalid = copy.deepcopy(base)
        g = invalid["games"][0]
        if kind == "duplicate":
            invalid["games"].append(copy.deepcopy(g))
        elif kind == "missing_pick":
            g["blue"]["picks"].pop()
        elif kind == "wrong_winner":
            g["winner"] = "A"
        elif kind == "mirror_draft":
            g["red"]["picks"][0] = "a"
        elif kind == "future":
            g["date"] = "2026-10-12"
        else:
            g["blue"]["picks"][:2] = ["元流之子(坦克)", "元流之子(法师)"]
        try:
            aggregate(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError(f"未拦截{kind}")
    print("PASS:计数、组合、未知Ban、零出场、镜像、模式分离、多版本和6类错误输入")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?")
    parser.add_argument("--output")
    parser.add_argument("--include-ultimate", action="store_true")
    parser.add_argument("--patch")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    require(args.input, "必须提供输入JSON，或使用--self-test")
    document = json.loads(Path(args.input).read_text(encoding="utf-8-sig"))
    result = aggregate(document, args.include_ultimate, args.patch)
    serialized = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(serialized + "\n", encoding="utf-8")
        print(json.dumps({"output": args.output, "counts": result["counts"], "coverage": result["coverage_status"], "warnings": result["warnings"]}, ensure_ascii=False))
    else:
        print(serialized)


if __name__ == "__main__":
    main()
