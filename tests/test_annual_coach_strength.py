import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from annual_coach_strength import count_drafts, load_ratings, rate_document, rate_position


def game(series, number, teams=("甲队", "乙队"), picks=None, bans=None):
    picks, bans = picks or {}, bans or {}
    data = {"series_id": series, "game_number": number, "game_id": f"{series}-{number}",
            "date": "2026-10-01", "mode": "draft", "winner": "blue",
            "source_url": "https://example.org/game"}
    for side, team in zip(("blue", "red"), teams):
        heroes = [f"{series}/{number}/{side}/{slot}" for slot in range(5)]
        roles = {}
        if side in picks:
            heroes[0], role = picks[side]
            roles[heroes[0]] = role
        data[side] = {"team": team, "picks": heroes, "roles": roles, "bans": bans.get(side, [])}
    return data


class AnnualCoachTests(unittest.TestCase):
    def test_used_pool_follows_team_across_side_swaps_and_resets_at_series(self):
        doc = {"event": "2026 KPL年度总决赛", "games": [
            game("一", 1, picks={"blue": ("甲英雄", "对抗路")}),
            game("一", 2, ("乙队", "甲队"), bans={"blue": ["甲英雄"]}),
            game("一", 3, ("乙队", "甲队"), picks={"blue": ("甲英雄", "中路")}),
            game("一", 4, bans={"red": ["甲英雄"]}),
            game("二", 1, bans={"blue": ["甲英雄"]}),
        ]}
        totals, rows = rate_document(doc)
        raw = totals["甲英雄"]
        self.assertEqual([raw[k] for k in ("all_picks", "bans", "eligible", "blocked_bans",
                                           "effective_bans", "released")], [2, 3, 4, 2, 1, 2])
        row = next(r for r in rows if r["hero"] == "甲英雄" and r["role"] == "中路")
        self.assertEqual((row["role_share"], row["picks"], row["wins"]), (0.5, 1, 1))
        self.assertAlmostEqual(row["priority"], 13 / 34)
        self.assertEqual((row["score"], row["open_score"], row["win_adjustment"]), (7.42, None, 0))

    def test_missing_series_history_unknown_bans_and_wrong_event_stop_scoring(self):
        first = game("一", 1)
        for item, event in [(game("一", 2), "2026 KPL年度总决赛"),
                            (game("一", 1, bans={"red": None}), "2026 KPL年度总决赛"),
                            (first, "2026 KPL夏季赛")]:
            with self.subTest(event=event, item=item["game_number"]), self.assertRaises(ValueError):
                count_drafts({"event": event, "games": [item]})
        peak = copy.deepcopy(first)
        peak["mode"] = "ultimate"
        with self.assertRaises(ValueError):
            count_drafts({"event": "2026 KPL年度总决赛", "games": [peak]})

    def test_yuanliu_consumes_one_family_across_games(self):
        doc = {"event": "2026 KPL年度总决赛", "games": [
            game("一", 1, picks={"blue": ("元流之子·坦克", "对抗路")}),
            game("一", 2, ("乙队", "甲队"), picks={"red": ("元流之子·射手", "发育路")}),
        ]}
        with self.assertRaisesRegex(ValueError, "重复选用"):
            count_drafts(doc)

    def test_win_adjustment_crosses_both_gates_and_never_replaces_the_pick(self):
        raw = dict(eligible=100, effective_bans=0, blocked_bans=0, released=100,
                   all_picks=20, bans=0, bp_games=20, unknown_role_picks=0)
        for picks, rank, expected in [(19, 1, 0), (20, 5, 0), (20, 4, 0.125)]:
            row = rate_position({**raw, "all_picks": picks, "bp_games": picks},
                                {"picks": picks, "wins": picks}, 100, rank, 10)
            self.assertEqual(row["win_adjustment"], expected)
            self.assertAlmostEqual(row["appearance_points"], 0.6 * picks / 100)
            self.assertEqual(row["open_score"], row["pick_score"])
        lost = rate_position(raw, {"picks": 20, "wins": 0}, 100, 4, 10)
        self.assertEqual(lost["win_adjustment"], -0.125)

    def test_frozen_official_snapshot_reference_and_null_outcomes(self):
        data = load_ratings(ROOT, "2026-11-09-source-through-2026-11-08")
        table = {(r["hero"], r["role"]): r for r in data["heroes"]}
        ao = table["敖隐", "发育路"]
        self.assertEqual((data["games"], data["ultimate_games"], ao["picks"], ao["wins"], ao["bans"],
                          ao["eligible"], ao["released"]), (232, 5, 72, 38, 64, 220, 156))
        self.assertEqual((ao["pick_score"], ao["score"], ao["open_score"]), (7.24, 8.39, 7.85))
        self.assertEqual(data["hero_totals"]["貂蝉"]["bans"], 1)
        self.assertNotIn(("貂蝉", "中路"), table)
        self.assertNotIn("大乔", data["hero_totals"])
        self.assertEqual(data["hero_totals"]["夏洛特"]["unknown_role_picks"], 1)
        self.assertEqual(sum(r["picks"] for r in table.values()), 2318)


if __name__ == "__main__":
    unittest.main()
