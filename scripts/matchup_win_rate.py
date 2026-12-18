"""按开打前相似阵容的实际胜负，估计当前双方 BP 的胜率。"""
from datetime import date
from fractions import Fraction
import json
from pathlib import Path

from aggregate_games import require, validate
from annual_coach_strength import ROLES, game_aliases, played_before_game, select_snapshot, source_kind


PRIOR_WINS_PER_SIDE = 5
MIN_OVERLAP = 3


def comparable_game(blue_roles, red_roles, game):
    """同一历史小局仅取重合度更高的对应方向。两种方向打平时弃用。"""
    candidates = []
    for blue_side, red_side in (("blue", "red"), ("red", "blue")):
        blue = game[blue_side]
        red = game[red_side]
        blue_positions = blue.get("roles", {})
        red_positions = red.get("roles", {})
        blue_matches = [hero for role, hero in blue_roles.items() if blue_positions.get(hero) == role]
        red_matches = [hero for role, hero in red_roles.items() if red_positions.get(hero) == role]
        total = len(blue_matches) + len(red_matches)
        if blue_matches and red_matches and total >= MIN_OVERLAP:
            rank = (total, min(len(blue_matches), len(red_matches)))
            candidates.append((rank, {
                "game_id": game["game_id"], "game_number": game["game_number"],
                "date": game["date"], "url": game["source_url"], "source_kind": source_kind(game["source_url"]),
                "blue_like_side": blue_side, "blue_like_team": blue["team"], "red_like_team": red["team"],
                "blue_matches": blue_matches, "red_matches": red_matches, "overlap": total,
                "blue_like_won": game["winner"] == blue_side,
            }))
    if not candidates or (len(candidates) == 2 and candidates[0][0] == candidates[1][0]):
        return None
    return max(candidates, key=lambda option: option[0])[1]


def similar_drafts(blue_roles, red_roles, history):
    samples = []
    for game in history:
        row = comparable_game(blue_roles, red_roles, game)
        if row is not None:
            samples.append(row)
    return samples


def win_fraction(wins, games):
    return Fraction(wins + PRIOR_WINS_PER_SIDE, games + 2 * PRIOR_WINS_PER_SIDE)


def sample_result(samples):
    games = len(samples)
    wins = sum(row["blue_like_won"] for row in samples)
    blue = round(100 * win_fraction(wins, games)) if games else None
    return {"games": games, "blue_wins": wins, "red_wins": games - wins,
            "blue_percent": blue, "red_percent": 100 - blue if games else None}


def overlap_evidence(samples, matchup):
    counts = [row["overlap"] for row in samples]
    highest = max(counts, default=0)
    thresholds = []
    last_threshold = min(2 * len(ROLES), max(MIN_OVERLAP + 1, highest + 1))
    for minimum in range(MIN_OVERLAP, last_threshold + 1):
        selected = [row for row in samples if row["overlap"] >= minimum]
        thresholds.append({"minimum": minimum, "exact_games": counts.count(minimum), **sample_result(selected)})
    coverage = {}
    for side in ("blue", "red"):
        coverage[side] = {hero: sum(hero in row[side + "_matches"] for row in samples)
                          for hero in matchup[side]["roles"].values()}
    return {"range": [min(counts), highest] if counts else [], "thresholds": thresholds, "coverage": coverage}


def check_earlier_predictions(history):
    """按当时实际可用样本逐局估算，计算可出值小局的平均概率平方误差。"""
    errors = []
    for target in history:
        roles = [{role: hero for hero, role in target[side].get("roles", {}).items() if role in ROLES}
                 for side in ("blue", "red")]
        if any(len(team) != len(ROLES) for team in roles):
            continue
        prior = (g for g in history if played_before_game(g, target))
        samples = similar_drafts(roles[0], roles[1], prior)
        if samples:
            p = win_fraction(sum(row["blue_like_won"] for row in samples), len(samples))
            errors.append(float(p - int(target["winner"] == "blue")) ** 2)
    return {"games": len(errors), "brier": sum(errors) / len(errors) if errors else None}


def history_for_matchup(matchup, context, games, snapshot_cutoff=None):
    """英雄卡可选赛后快照，PK 始终再按本场和用户给定的最早边界截取。"""
    history = games
    limits = []
    if context.get("before_game"):
        boundary = {"date": context["before_game_date"], "series_id": context["before_game_series_id"],
                    "game_number": context["before_game_number"]}
        history = [g for g in history if played_before_game(g, boundary)]
        limits.append((boundary["date"], f'{boundary["date"]} 第 {boundary["game_number"]} 局开打前'))
    elif context.get("before_date"):
        day = context["before_date"]
        history = [g for g in history if g["date"] < day]
        limits.append((day, f"{day} 赛日之前"))

    day = matchup.get("presentation", {}).get("match_date")
    if day is not None:
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except (ValueError, TypeError):
            return [], "", "比赛日期待核"
    game_id = matchup.get("game_id")
    target = None
    if game_id is not None:
        hits = [g for g in games if isinstance(game_id, str) and game_id in game_aliases(g)]
        if len(hits) == 1:
            target = hits[0]
            if day and target["date"] != day:
                return [], "", "小局编号与比赛日期不符"
        elif not day:
            return [], "", "所选存档中缺少目标小局的比赛日期"
    elif not day:
        # 旧输入可能只带选人。唯一对应的实战（含对调阵营）也应排除本局。
        sides = {frozenset(matchup[s]["roles"].values()) for s in ("blue", "red")}
        hits = [g for g in games if {frozenset(g[s]["picks"]) for s in ("blue", "red")} == sides]
        if len(hits) > 1 and context.get("before_game"):
            exact = [g for g in hits if g["game_id"] == context["before_game"]]
            if exact:
                hits = exact
        if len(hits) > 1:
            return [], "", "同阵容有多场记录，需注明小局编号或赛日"
        if hits:
            target = hits[0]

    if target:
        history = [g for g in history if played_before_game(g, target)]
        limits.append((target["date"], f'{target["date"]} 第 {target["game_number"]} 局开打前'))
    elif day:
        history = [g for g in history if g["date"] < day]
        limits.append((day, f"{day} 赛日之前"))
    scope = "，且限于".join(dict.fromkeys(label for _, label in limits))
    if not limits:
        scope = f"模拟对阵 · 存档截至 {snapshot_cutoff}" if snapshot_cutoff else "以所选存档截止日模拟对阵"
    elif snapshot_cutoff and all(snapshot_cutoff < day_limit for day_limit, _ in limits):
        scope += f"（存档截至 {snapshot_cutoff}）"
    return history, scope, ""


def estimate_matchup(matchup, context, skill_dir):
    folder = (Path(skill_dir) / "references/data").resolve()
    snapshot = select_snapshot(folder, context["snapshot_id"])
    mode = matchup["mode"]
    key = "draft_bp" if mode == "draft" else "ultimate_bp"
    path = (folder / snapshot[key]).resolve()
    require(path.is_relative_to(folder) and path.is_file(), "所选快照缺少该模式的逐局记录")
    source = json.loads(path.read_text(encoding="utf-8-sig"))
    games = source["games"]
    expected = snapshot["draft_games"] if mode == "draft" else snapshot["ultimate_games"]
    require(len(games) == expected and all(g["mode"] == mode and g["date"] <= snapshot["last_completed_date"]
                                           for g in games), "胜率样本与所选快照的模式、数量或日期不符")
    if games:
        validate(source)
    history, scope, reason = history_for_matchup(matchup, context, games, snapshot["last_completed_date"])
    samples = similar_drafts(matchup["blue"]["roles"], matchup["red"]["roles"], history)
    samples.sort(key=lambda r: (r["overlap"], r["date"], r["game_id"]), reverse=True)
    if not reason and not samples:
        reason = "这个时点还没有已完赛的同模式小局" if not history else "尚无达到匹配条件的历史小局"
    return {
        "method": "similar-role-drafts-v1", "scope": scope, "mode": mode, "reason": reason,
        "snapshot_id": snapshot["id"], "history_games": len(history),
        "history_last_date": max((g["date"] for g in history), default=None),
        **sample_result(samples), "prior_wins_per_side": PRIOR_WINS_PER_SIDE, "samples": samples,
        "overlap": overlap_evidence(samples, matchup),
        "backtest": check_earlier_predictions(history),
    }
