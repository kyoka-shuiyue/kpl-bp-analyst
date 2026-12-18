#!/usr/bin/env python3
"""Pure role-anchor scoring for a single hero, without match-up corrections."""

from datetime import date
import math
from urllib.parse import urlparse


METHOD_VERSION = "pure-role-anchors-v1-20261106"
EXCLUDED_TERMS = frozenset(
    {"matchup_counter", "partner_synergy", "player_form", "raw_win_rate_formula"}
)
PURE_FIELDS = frozenset(
    {
        "method",
        "anchor",
        "half_step",
        "status",
        "as_of",
        "core_contribution",
        "ordinary_cost",
        "peer_comparison",
        "excluded_terms",
        "sources",
        "evidence_limits",
    }
)
FORBIDDEN_PROFILE_FIELDS = frozenset(
    {"mechanism_factors", "mechanism_evidence", "mechanism_weights", "weights"}
)


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _finite_number(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _text(value, minimum=1):
    return isinstance(value, str) and len(value.strip()) >= minimum


def _valid_iso_date(value):
    if not isinstance(value, str):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def pure_strength(profile):
    """Validate a pure role-anchor profile and return its 0.5-step score."""
    _require(isinstance(profile, dict), "纯强度profile须为对象")
    _require(
        not (FORBIDDEN_PROFILE_FIELDS & set(profile)),
        "纯强度profile不得混入v5机制因子、依据或权重",
    )

    role = profile.get("role")
    _require(isinstance(role, str) and role.strip(), "纯强度profile缺少有效位置")
    _require(profile.get("rating_basis") == "analyst", "纯强度rating_basis须为analyst")
    _require(
        profile.get("strength_source") == "pure_role_anchor",
        "纯强度来源须为pure_role_anchor",
    )
    scope = profile.get("scope_notes")
    _require(
        _text(scope, 24)
        and role in scope
        and any(token in scope.lower() for token in ("版本", "补丁", "patch")),
        "scope_notes须具体说明位置与版本限制",
    )

    for key in ("damage", "tanking"):
        if key in profile:
            value = profile[key]
            _require(
                _finite_number(value) and 0 <= value <= 10,
                f"{key}须为0–10有限分",
            )

    evidence = profile.get("pure_strength")
    _require(isinstance(evidence, dict), "纯强度依据须为对象")
    _require(set(evidence) == PURE_FIELDS, "pure_strength字段缺失或多余")
    _require(evidence.get("method") == METHOD_VERSION, "纯强度method版本不符")

    anchor = evidence.get("anchor")
    _require(type(anchor) is int and 0 <= anchor <= 10, "anchor须为0–10整数")
    half_step = evidence.get("half_step")
    _require(
        _finite_number(half_step) and half_step in (0, 0.5),
        "half_step只能为0或0.5",
    )
    status = evidence.get("status")
    _require(
        isinstance(status, str)
        and status in {"provisional_reference", "reviewed_reference"},
        "纯强度status无效",
    )
    _require(_valid_iso_date(evidence.get("as_of")), "as_of须为有效ISO日期")

    for key in ("core_contribution", "ordinary_cost", "peer_comparison"):
        _require(_text(evidence.get(key), 12), f"{key}须为至少12字的具体说明")

    excluded = evidence.get("excluded_terms")
    _require(
        isinstance(excluded, list)
        and len(excluded) == len(EXCLUDED_TERMS)
        and all(isinstance(item, str) for item in excluded)
        and set(excluded) == EXCLUDED_TERMS,
        "excluded_terms须恰含四个排除项",
    )

    sources = evidence.get("sources")
    _require(isinstance(sources, list) and bool(sources), "sources须为非空列表")
    for source in sources:
        _require(
            isinstance(source, dict) and set(source) == {"url", "supports"},
            "source须且只能含url与supports",
        )
        url = source.get("url")
        parsed = urlparse(url) if isinstance(url, str) else None
        _require(
            parsed is not None
            and parsed.scheme == "https"
            and bool(parsed.hostname)
            and not any(character.isspace() for character in url),
            "source.url须为有效HTTPS地址",
        )
        _require(_text(source.get("supports"), 12), "source.supports须为具体依据")

    limits = evidence.get("evidence_limits")
    _require(
        isinstance(limits, list)
        and bool(limits)
        and all(_text(item) for item in limits),
        "evidence_limits须为非空字符串列表",
    )

    score = anchor + half_step
    _require(score <= 10, "纯强度分不得超过10")
    strength = profile.get("strength")
    _require(
        _finite_number(strength)
        and 0 <= strength <= 10
        and strength == score,
        "strength须等于纯位置锚点分与半分修正之和",
    )
    return float(score)
