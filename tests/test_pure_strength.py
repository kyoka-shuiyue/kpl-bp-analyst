import copy
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import score_bp
from mechanism_strength import mechanism_strength
from pure_hero_strength import METHOD_VERSION, pure_strength
from test_v5_scoring import v5_matchup


def pure_profile(role, anchor=7, half_step=0.5):
    return {
        "role": role,
        "strength": anchor + half_step,
        "rating_basis": "analyst",
        "strength_source": "pure_role_anchor",
        "scope_notes": f"该英雄在{role}承担团队职责；比赛服版本及补丁差异可能改变判断。",
        "pure_strength": {
            "method": METHOD_VERSION,
            "anchor": anchor,
            "half_step": half_step,
            "status": "provisional_reference",
            "as_of": "2026-11-06",
            "core_contribution": "该位置承担先手控制并为队伍争取视野与输出窗口。",
            "ordinary_cost": "关键技能进入空档时缺少直接脱身手段，需要队友保护。",
            "peer_comparison": "相较同位置参照英雄，优势集中在稳定控制而非持续输出。",
            "excluded_terms": [
                "matchup_counter",
                "partner_synergy",
                "player_form",
                "raw_win_rate_formula",
            ],
            "sources": [
                {
                    "url": "https://example.com/hero/reference",
                    "supports": "官方技能资料支持该英雄基础控制范围与团队职责判断。",
                }
            ],
            "evidence_limits": ["未核对比赛服差异，结论限于当前版本参考。"],
        },
    }


def pure_matchup():
    matchup = copy.deepcopy(score_bp.test_matchup(7))
    matchup["formula_version"] = score_bp.VERSION_PURE
    for side, opponent in (("blue", "red"), ("red", "blue")):
        team = matchup[side]
        enemy = matchup[opponent]
        team["hero_profiles"] = {
            hero: pure_profile(role)
            for role, hero in team["roles"].items()
        }
        team["dimensions"]["strength"]["parts"]["role_strength"] = 7.5
        own_heroes = list(team["roles"].values())
        opposing_heroes = list(enemy["roles"].values())
        team["counter_links"] = [
            {
                "id": f"{side}-pure-counter",
                "actors": [own_heroes[0]],
                "targets": [opposing_heroes[0]],
                "score": 6,
                "level": "中",
                "mechanism": "该关系只陈述固定英雄组合中的技能作用方向。",
                "condition": "此关系需要目标进入技能可覆盖的有效距离。",
                "response": "对手可通过调整站位避免承担该技能的完整效果。",
            }
        ]
    return matchup


class PureStrengthTests(unittest.TestCase):
    def assert_profile_rejected(self, mutate):
        profile = pure_profile("打野")
        mutate(profile)
        with self.assertRaises(ValueError):
            pure_strength(profile)

    def test_score_is_recomputable_on_half_step_scale(self):
        self.assertEqual(pure_strength(pure_profile("打野", 7, 0)), 7.0)
        self.assertEqual(pure_strength(pure_profile("打野", 7, 0.5)), 7.5)
        self.assertEqual(pure_strength(pure_profile("打野", 10, 0)), 10.0)

    def test_pure_profiles_do_not_require_damage_tanking_or_peak_lookup(self):
        matchup = pure_matchup()

        result = score_bp.compare(matchup)

        for side in ("blue", "red"):
            self.assertEqual(result[side]["scores_0_10"]["strength"], 7.5)
            for profile in result[side]["hero_profiles"].values():
                self.assertNotIn("damage", profile)
                self.assertNotIn("tanking", profile)
                self.assertNotIn("peak_lookup", profile)
        self.assertEqual(
            result["score_status"],
            "pure_strength_with_legacy_other_dimensions_unvalidated",
        )

    def test_v4_and_v5_inputs_remain_accepted_with_legacy_status(self):
        v4_result = score_bp.compare(score_bp.test_matchup())
        v5_result = score_bp.compare(v5_matchup())

        self.assertEqual(v4_result["formula_version"], score_bp.VERSION_V4)
        self.assertEqual(v5_result["formula_version"], score_bp.VERSION_V5)
        self.assertEqual(v4_result["score_status"], "legacy_heuristic_unvalidated")
        self.assertEqual(v5_result["score_status"], "legacy_heuristic_unvalidated")

    def test_professional_results_and_bp_fields_do_not_change_pure_score(self):
        profile = pure_profile("打野")
        baseline = pure_strength(profile)
        profile.update(
            kpl_role_games=500,
            kpl_wins=0,
            kpl_losses=500,
            pick_rate=0.99,
            ban_rate=0.98,
            bp_rate=1.0,
        )
        profile["damage"] = 0
        profile["tanking"] = 10

        self.assertEqual(pure_strength(profile), baseline)

    def test_counter_synergy_and_opponent_changes_do_not_change_pure_score(self):
        original = pure_matchup()
        baseline = score_bp.compare(original)
        changed = copy.deepcopy(original)
        for profile in changed["blue"]["hero_profiles"].values():
            profile.update(kpl_role_games=99, kpl_wins=0, kpl_losses=99, bp_rate=1.0)
        changed["blue"]["counter_links"][0].update(score=9, level="强")
        changed["blue"]["synergy_links"][0].update(score=9, level="强")
        changed["blue"]["dimensions"]["counter"]["parts"]["core_denial"] = 2
        changed["blue"]["dimensions"]["synergy"]["parts"]["sequence"] = 9
        _, opposing_hero = next(iter(changed["red"]["roles"].items()))
        opposing_profile = changed["red"]["hero_profiles"][opposing_hero]
        opposing_profile["pure_strength"]["anchor"] = 8
        opposing_profile["pure_strength"]["half_step"] = 0
        opposing_profile["strength"] = 8
        changed["red"]["dimensions"]["strength"]["parts"]["role_strength"] = 7.6
        updated = score_bp.compare(changed)

        original_scores = {
            hero: pure_strength(profile)
            for hero, profile in original["blue"]["hero_profiles"].items()
        }
        changed_scores = {
            hero: pure_strength(profile)
            for hero, profile in changed["blue"]["hero_profiles"].items()
        }
        self.assertEqual(changed_scores, original_scores)
        self.assertEqual(
            updated["blue"]["scores_0_10"]["strength"],
            baseline["blue"]["scores_0_10"]["strength"],
        )
        self.assertEqual(
            updated["red"]["scores_0_10"]["strength"],
            7.6,
        )
        self.assertNotEqual(
            updated["blue"]["scores_0_10"]["counter"],
            baseline["blue"]["scores_0_10"]["counter"],
        )
        self.assertNotEqual(
            updated["blue"]["scores_0_10"]["synergy"],
            baseline["blue"]["scores_0_10"]["synergy"],
        )

    def test_changing_team_strength_only_changes_strength_axis_and_its_total_points(self):
        matchup = pure_matchup()
        original = score_bp.compare(matchup)
        role, hero = next(iter(matchup["blue"]["roles"].items()))
        profile = matchup["blue"]["hero_profiles"][hero]
        original_hero_scores = {
            name: pure_strength(item)
            for name, item in matchup["blue"]["hero_profiles"].items()
        }
        profile["pure_strength"]["anchor"] = 8
        profile["pure_strength"]["half_step"] = 0
        profile["strength"] = 8
        matchup["blue"]["dimensions"]["strength"]["parts"]["role_strength"] = 7.6

        changed = score_bp.compare(matchup)
        old_blue = original["blue"]
        new_blue = changed["blue"]

        self.assertEqual(new_blue["scores_0_10"]["strength"], 7.6)
        changed_hero_scores = {
            name: pure_strength(item)
            for name, item in matchup["blue"]["hero_profiles"].items()
        }
        self.assertEqual(changed_hero_scores[hero], 8.0)
        self.assertEqual(
            {name: value for name, value in changed_hero_scores.items() if name != hero},
            {name: value for name, value in original_hero_scores.items() if name != hero},
        )
        self.assertAlmostEqual(new_blue["points"]["strength"] - old_blue["points"]["strength"], 0.15)
        self.assertAlmostEqual(new_blue["total"] - old_blue["total"], 0.15)
        for dimension in ("counter", "synergy"):
            self.assertEqual(new_blue["scores_0_10"][dimension], old_blue["scores_0_10"][dimension])
            self.assertEqual(new_blue["points"][dimension], old_blue["points"][dimension])
        for dimension in score_bp.CAPS:
            if dimension != "strength":
                self.assertEqual(
                    new_blue["scores_0_10"][dimension],
                    old_blue["scores_0_10"][dimension],
                )
        self.assertEqual(changed["probability_kind"], original["probability_kind"])
        self.assertEqual(changed["probability_formula"], original["probability_formula"])

    def test_invalid_anchor_half_step_status_date_and_strength_are_rejected(self):
        mutations = (
            lambda p: p["pure_strength"].update(anchor=True),
            lambda p: p["pure_strength"].update(anchor=-1),
            lambda p: p["pure_strength"].update(anchor=11),
            lambda p: p["pure_strength"].update(anchor=7.0),
            lambda p: p["pure_strength"].update(anchor=float("nan")),
            lambda p: p["pure_strength"].update(half_step=True),
            lambda p: p["pure_strength"].update(half_step=0.25),
            lambda p: p["pure_strength"].update(half_step=float("nan")),
            lambda p: p["pure_strength"].update(anchor=10, half_step=0.5),
            lambda p: p["pure_strength"].update(status="unreviewed"),
            lambda p: p["pure_strength"].update(as_of="2026-02-30"),
            lambda p: p["pure_strength"].update(as_of="2026-2-3"),
            lambda p: p.update(strength=float("nan")),
            lambda p: p.update(strength=7.0),
            lambda p: p.update(strength=7.5000001),
        )
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                self.assert_profile_rejected(mutate)

    def test_missing_or_invalid_evidence_and_scope_are_rejected(self):
        mutations = (
            lambda p: p["pure_strength"].pop("core_contribution"),
            lambda p: p["pure_strength"].update(ordinary_cost="太短"),
            lambda p: p["pure_strength"].update(peer_comparison="太短"),
            lambda p: p["pure_strength"].update(excluded_terms=["matchup_counter"]),
            lambda p: p["pure_strength"].update(sources=[]),
            lambda p: p["pure_strength"].update(sources=[{"url": "http://example.com", "supports": "依据文本足够具体且长度合适。"}]),
            lambda p: p["pure_strength"].update(sources=[{"url": "https://example.com", "supports": "短"}]),
            lambda p: p["pure_strength"].update(evidence_limits=[]),
            lambda p: p.update(scope_notes="仅说明打野职责，版本范围没有说明。"),
            lambda p: p.update(scope_notes="说明中路职责，但仅包含比赛环境而未提版本边界。"),
        )
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                self.assert_profile_rejected(mutate)

    def test_v5_mechanism_factors_evidence_and_weights_cannot_mix_into_pure_profile(self):
        forbidden_fields = (
            "mechanism_factors",
            "mechanism_evidence",
            "mechanism_weights",
            "weights",
        )
        for field in forbidden_fields:
            with self.subTest(field=field):
                self.assert_profile_rejected(lambda profile, key=field: profile.update({key: {}}))

    def test_optional_damage_or_tanking_must_be_valid_but_are_not_factors(self):
        profile = pure_profile("打野")
        baseline = pure_strength(profile)
        profile.update(damage=0, tanking=10)
        self.assertEqual(pure_strength(profile), baseline)
        for field, value in (("damage", math.nan), ("tanking", 11)):
            with self.subTest(field=field):
                invalid = pure_profile("打野")
                invalid[field] = value
                with self.assertRaises(ValueError):
                    pure_strength(invalid)

    def test_fixed_v5_mechanism_module_remains_unchanged(self):
        factors = {"role_execution": 8, "reliability": 7, "utility": 6, "economy": 6}
        self.assertEqual(mechanism_strength(factors), 6.95)


if __name__ == "__main__":
    unittest.main()
