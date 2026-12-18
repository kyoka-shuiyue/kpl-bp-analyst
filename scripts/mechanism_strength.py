#!/usr/bin/env python3
"""Fixed v5 mechanism baseline formula for a single hero's assigned role."""
from collections.abc import Mapping
import math
from types import MappingProxyType


MECHANISM_WEIGHTS = MappingProxyType({
    'role_execution': 0.35,
    'reliability': 0.25,
    'utility': 0.20,
    'economy': 0.20,
})
FACTOR_KEYS = frozenset(MECHANISM_WEIGHTS)


def finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_weights(weights):
    """Reject configurable variants: v5 weights are part of its fixed version."""
    if not isinstance(weights, Mapping) or set(weights) != FACTOR_KEYS:
        raise ValueError('机制强度权重须使用v5固定四因子')
    for key, expected in MECHANISM_WEIGHTS.items():
        value = weights[key]
        if not finite_number(value) or not math.isclose(value, expected, rel_tol=0, abs_tol=1e-12):
            raise ValueError('机制强度权重与v5固定公式不符')


def mechanism_strength(factors, weights=None):
    """Return M = .35*role_execution + .25*reliability + .20*utility + .20*economy."""
    if not isinstance(factors, Mapping) or set(factors) != FACTOR_KEYS:
        raise ValueError('mechanism_factors须且只能含四个v5机制因子')
    for key, value in factors.items():
        if not finite_number(value) or not 0 <= value <= 10:
            raise ValueError(f'mechanism_factors/{key}须为0–10有限数')
    if weights is not None:
        validate_weights(weights)
    return sum(factors[key] * weight for key, weight in MECHANISM_WEIGHTS.items())
