"""Métrique inter-moteurs ``significance`` : p de l'analyse de rangs globale
(Wilcoxon / Friedman par permutation exacte, ``evaluation.rank_tests``)."""

from __future__ import annotations

from fractions import Fraction

import pytest

from cinoc.evaluation.context import CrossEngineContext
from cinoc.evaluation.metrics.stats import significance


def _f(*values: float | None) -> tuple[Fraction | None, ...]:
    return tuple(
        None if v is None else Fraction(v).limit_denominator(1000) for v in values
    )


def _ctx(per_pipeline: dict[str, tuple[Fraction | None, ...]]) -> CrossEngineContext:
    return CrossEngineContext(metric="cer", per_pipeline=per_pipeline)


def test_significant_difference_low_pvalue() -> None:
    # A systématiquement meilleur que B sur 10 docs → p = 2^(1 − 10), exacte
    value, support = significance.fn(
        _ctx({"A": _f(*[0.1] * 10), "B": _f(*[0.3] * 10)})
    )
    assert support == 10
    assert value == pytest.approx(2.0 ** (1 - 10))


def test_no_difference_returns_none() -> None:
    same = _f(*[0.2] * 6)
    value, support = significance.fn(_ctx({"A": same, "B": same}))
    assert value is None  # variance nulle : « non calculé », jamais une erreur
    assert support == 6


def test_there_is_no_power_floor_any_more() -> None:
    """``MIN_SUPPORT`` est supprimé (§ 2.1 d) : cinq paires distinctes se calculent
    — la p exacte vaut 2^(1 − 5) = 0,0625, et c'est le diagnostic n₀ qui dit
    qu'aucun rejet n'y est possible, pas un « non calculé »."""
    a = _f(0.10, 0.11, 0.12, 0.13, 0.14)
    b = _f(0.30, 0.31, 0.32, 0.33, 0.34)
    value, support = significance.fn(_ctx({"A": a, "B": b}))
    assert value == pytest.approx(0.0625)
    assert support == 5


def test_one_document_is_computed_exactly() -> None:
    # Un seul signe, deux issues équiprobables : p = 1 exactement.
    value, support = significance.fn(_ctx({"A": _f(0.1), "B": _f(0.2)}))
    assert value == 1.0
    assert support == 1


def test_single_pipeline_returns_none() -> None:
    value, support = significance.fn(_ctx({"A": _f(0.1, 0.2)}))
    assert value is None
    assert support == 0


def test_incomplete_documents_are_dropped() -> None:
    # doc où B est None → exclu (le support compte les documents communs)
    _, support = significance.fn(
        _ctx({"A": _f(0.1, 0.1, 0.1), "B": _f(0.3, 0.3, None)})
    )
    assert support == 2


def test_three_engines_use_friedman() -> None:
    eight = range(8)
    a = _f(*[0.1 for _ in eight])
    b = _f(*[0.4 for _ in eight])
    c = _f(*[0.2 for _ in eight])
    value, support = significance.fn(_ctx({"A": a, "B": b, "C": c}))
    assert support == 8
    assert value is not None
