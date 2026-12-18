import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from annual_coach_strength import ROLES
from matchup_win_rate import comparable_game, estimate_matchup, history_for_matchup, overlap_evidence


def archived(name):
    return json.loads((ROOT / "references/data" / name).read_text(encoding="utf-8"))


def sample_game(blue_picks, red_picks):
    return {
        "game_id": "example-G1", "game_number": 1, "series_id": "example", "date": "2026-10-01",
        "source_url": "https://example.org/game", "winner": "blue",
        "blue": {"team": "甲", "picks": blue_picks, "roles": dict(zip(blue_picks, ROLES))},
        "red": {"team": "乙", "picks": red_picks, "roles": dict(zip(red_picks, ROLES))},
    }


class MatchupWinRateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matchup = archived("example-matchup-annual-platinum.json")
        cls.context = {"snapshot_id": cls.matchup["statistics_snapshot"]}
        cls.snapshot = archived("manifest.json")["latest_snapshot"]

    def test_reference_game_counts_once_even_after_swapping_sides(self):
        estimate = estimate_matchup(self.matchup, self.context, ROOT)
        self.assertEqual((estimate["history_games"], estimate["games"], estimate["blue_wins"],
                          estimate["red_wins"], estimate["blue_percent"], estimate["red_percent"]),
                         (88, 18, 6, 12, 39, 61))
        self.assertEqual(len({r["game_id"] for r in estimate["samples"]}), 18)
        self.assertEqual(estimate["backtest"]["games"], 74)
        self.assertAlmostEqual(estimate["backtest"]["brier"], 0.264, places=3)
        self.assertEqual(sum(r["blue_like_side"] == "red" for r in estimate["samples"]), 7)
        swapped = {**self.matchup, "blue": self.matchup["red"], "red": self.matchup["blue"]}
        reverse = estimate_matchup(swapped, self.context, ROOT)
        self.assertEqual((reverse["blue_percent"], reverse["red_percent"]), (61, 39))
        self.assertEqual({r["game_id"]: r["blue_like_won"] for r in estimate["samples"]},
                         {r["game_id"]: not r["blue_like_won"] for r in reverse["samples"]})

    def test_match_direction_uses_roles_and_both_sides(self):
        blue = dict(zip(ROLES, ["B0", "B1", "B2", "B3", "B4"]))
        red = dict(zip(ROLES, ["R0", "R1", "R2", "R3", "R4"]))
        # 正向 3+1、反向 2+2，取两侧都有更充分证据的反向。
        balanced = sample_game(["B0","B1","B2","R3","R4"], ["R0","X1","X2","B3","B4"])
        row = comparable_game(blue, red, balanced)
        self.assertEqual((row["blue_like_side"], row["blue_like_won"]), ("red", False))
        tied = sample_game(["B0","B1","R2","R3","X4"], ["R0","R1","B2","B3","Y4"])
        self.assertIsNone(comparable_game(blue, red, tied))
        one_sided = sample_game(list(blue.values()), ["X0","X1","X2","X3","X4"])
        self.assertIsNone(comparable_game(blue, red, one_sided))
        wrong_roles = sample_game(["B1","B2","B0","X3","X4"], ["R0","Y1","Y2","Y3","Y4"])
        self.assertIsNone(comparable_game(blue, red, wrong_roles))

    def test_thresholds_share_the_same_prior_and_count_exact_overlaps_separately(self):
        evidence = estimate_matchup(self.matchup, self.context, ROOT)["overlap"]
        self.assertEqual(evidence["range"], [3, 4])
        keys = ("minimum", "exact_games", "games", "blue_wins", "red_wins", "blue_percent", "red_percent")
        self.assertEqual([tuple(row[k] for k in keys) for row in evidence["thresholds"]],
                         [(3, 13, 18, 6, 12, 39, 61), (4, 5, 5, 2, 3, 47, 53), (5, 0, 0, 0, 0, None, None)])
        self.assertEqual(evidence["coverage"]["red"]["宫本武藏"], 0)
        self.assertEqual(evidence["coverage"]["blue"]["大司命"], 2)
        swapped = {**self.matchup, "blue": self.matchup["red"], "red": self.matchup["blue"]}
        reverse = estimate_matchup(swapped, self.context, ROOT)["overlap"]
        self.assertEqual([(t["blue_percent"], t["red_percent"]) for t in reverse["thresholds"]],
                         [(61, 39), (53, 47), (None, None)])
        self.assertEqual(evidence["coverage"]["red"], reverse["coverage"]["blue"])

    def test_full_overlap_stops_at_ten(self):
        row = {"overlap": 10, "blue_like_won": True,
               **{s + "_matches": list(self.matchup[s]["roles"].values()) for s in ("blue", "red")}}
        result = overlap_evidence([row], self.matchup)
        self.assertEqual(result["range"], [10, 10])
        self.assertEqual(result["thresholds"][-1]["minimum"], 10)
        self.assertEqual(result["thresholds"][-1]["games"], 1)

    def test_boundaries_exclude_target_and_later_results(self):
        games = archived(self.snapshot["draft_bp"])["games"]
        target = next(g for g in games if g["game_id"] == "KPL2026S3M2W3D1-G2")
        history, _, _ = history_for_matchup(self.matchup, self.context, games)
        on_target_day = [g for g in history if g["date"] == target["date"]]
        self.assertEqual([(g["series_id"], g["game_number"]) for g in on_target_day],
                         [(target["series_id"], 1)])
        self.assertFalse(any(g["date"] > target["date"] for g in history))
        older = {**self.context, "before_date": "2026-10-08"}
        clipped, _, _ = history_for_matchup(self.matchup, older, games)
        self.assertEqual({g["game_id"] for g in clipped},
                         {g["game_id"] for g in history if g["date"] < "2026-10-08"})
        old_input = {"mode": "draft", "blue": self.matchup["blue"], "red": self.matchup["red"]}
        inferred, _, _ = history_for_matchup(old_input, {"before_date": "2026-11-09"}, games)
        self.assertEqual(inferred, history)

    def test_display_includes_archive_date_when_it_limits_the_requested_time(self):
        games = archived(self.snapshot["draft_bp"])["games"]
        m = {**self.matchup, "game_id": "未来小局", "presentation": {"match_date": "2026-11-14"}}
        scoped, label, reason = history_for_matchup(m, self.context, games, "2026-11-08")
        self.assertEqual(reason, "")
        self.assertEqual(scoped, games)
        self.assertEqual(label, "2026-11-14 赛日之前（存档截至 2026-11-08）")

    def test_first_game_and_peak_never_receive_a_draft_default(self):
        first = {**self.matchup, "game_id": "2026100201-G1", "presentation": {}}
        result = estimate_matchup(first, self.context, ROOT)
        self.assertEqual((result["history_games"], result["games"], result["blue_percent"], result["red_percent"]),
                         (0, 0, None, None))
        self.assertEqual(result["backtest"], {"games": 0, "brier": None})
        self.assertFalse(result["overlap"]["range"])
        self.assertTrue(all(t["games"] == 0 and t["red_percent"] is None for t in result["overlap"]["thresholds"]))
        peaks = archived(self.snapshot["ultimate_bp"])["games"]
        peak = max(peaks, key=lambda g: (g["date"], g["game_number"]))
        last_peak = {"mode": "ultimate", "game_id": peak["game_id"]}
        for side in ("blue", "red"):
            last_peak[side] = {"roles": {r: h for h, r in peak[side]["roles"].items()}}
        result = estimate_matchup(last_peak, self.context, ROOT)
        self.assertEqual(result["history_games"], len(peaks) - 1)
        self.assertTrue({g["game_id"] for g in result["samples"]} <=
                        {g["game_id"] for g in peaks if g["game_id"] != peak["game_id"]})
