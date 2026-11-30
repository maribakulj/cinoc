"""Les procédures de l'inférence = celles de scipy et de l'énumération, sur des
tirages seedés (tranche I, A3, A5, A9).

La référence est recalculée ici **sans le code de Cinoc** :

- SF (p et IC) : ``scipy.stats.permutation_test`` (``permutation_type="samples"``,
  exacte) sur r_d(δ) = e_d − δ·n_d ; l'IC se vérifie à ses bornes (accepté juste en
  dedans, rejeté juste en dehors) ;
- Wilcoxon : ``scipy.stats.wilcoxon(zero_method="wilcox",
  method=PermutationMethod(n_resamples=np.inf))`` ;
- Friedman et Nemenyi : énumération exhaustive des permutations de rangs dans chaque
  document (``itertools``) ;
- Holm sous sa forme **descendante** (rejeter tant que p₍ⱼ₎ ≤ α/(m − j + 1), arrêter
  au premier échec) — Cinoc, lui, compare des p ajustées : deux formulations, mêmes
  rejets.
"""

from __future__ import annotations

import itertools
import math
from fractions import Fraction

import numpy as np
import pytest
from scipy import stats  # type: ignore[import-untyped]

from cinoc.evaluation.inference import holm_adjusted, required_units
from cinoc.evaluation.rank_tests import friedman_test, mid_ranks, wilcoxon_test
from cinoc.evaluation.sign_flip import ALPHA, draws_for, sign_flip

_SEED = 20261130


def _scipy_sf(r: np.ndarray) -> float:
    """p de changement de signe exacte de scipy : A et B échangés dans chaque unité."""
    a, b = (r + 1000.0) / 2.0, (1000.0 - r) / 2.0

    def statistique(x: np.ndarray, y: np.ndarray, axis: int) -> np.ndarray:
        return np.asarray((x - y).sum(axis=axis))

    return float(
        stats.permutation_test(
            (a, b),
            statistique,
            permutation_type="samples",
            n_resamples=np.inf,
            alternative="two-sided",
            vectorized=True,
        ).pvalue
    )


def test_sf_p_equals_scipy_permutation_test_on_random_units() -> None:
    rng = np.random.default_rng(_SEED)
    for _ in range(120):
        n = int(rng.integers(2, 11))
        e = rng.integers(-9, 14, n).astype(float)
        units = rng.integers(0, 150, n).astype(float)
        units[0] = max(units[0], 1.0)
        result = sign_flip(e, units, seed=0)
        assert result.n_draws is None
        assert result.p == pytest.approx(_scipy_sf(e), abs=1e-12)


def test_sf_interval_is_the_inversion_of_the_same_test() -> None:
    """Aux bornes publiées : p(δ) > α un peu en dedans, ≤ α un peu en dehors ; un
    côté non borné se lit ``None`` et reste accepté loin de la borne."""
    rng = np.random.default_rng(_SEED + 1)
    checked = 0
    for _ in range(40):
        n = int(rng.integers(5, 10))
        e = rng.integers(-3, 9, n).astype(float)
        units = rng.integers(20, 120, n).astype(float)
        result = sign_flip(e, units, seed=0)
        for bound, step in ((result.ci_low, -1), (result.ci_high, +1)):
            if bound is None:
                far = float(e.sum() / units.sum()) + step * 50.0
                assert _scipy_sf(e - far * units) > ALPHA
                continue
            inside = bound - step * 1e-6
            outside = bound + step * 1e-6
            assert _scipy_sf(e - inside * units) > ALPHA, (bound, e, units)
            assert _scipy_sf(e - outside * units) <= ALPHA, (bound, e, units)
            checked += 1
    assert checked > 20


def test_wilcoxon_equals_scipy_permutation_method_on_random_differences() -> None:
    rng = np.random.default_rng(_SEED + 2)
    for _ in range(150):
        n = int(rng.integers(2, 15))
        raw = rng.integers(-6, 9, n)  # zéros et ex æquo fréquents
        if not np.any(raw):
            continue
        differences = [Fraction(int(x), 64) for x in raw]
        got = wilcoxon_test(differences, seed=0, draws=9_999)
        nonzero = int(np.count_nonzero(raw))
        if nonzero < 2:
            assert got.p == 1.0
            continue
        expected = stats.wilcoxon(
            raw / 64.0,
            zero_method="wilcox",
            method=stats.PermutationMethod(n_resamples=np.inf),
        ).pvalue
        assert got.p == pytest.approx(float(expected), abs=1e-12)
        assert (got.n_documents, got.n_nonzero) == (n, nonzero)


def _enumerated_friedman(rows: list[list[Fraction]]) -> tuple[float, list[float]]:
    """(p de Friedman, p de Nemenyi par paire) par énumération des permutations."""
    ranks = [mid_ranks(row) for row in rows]
    k = len(rows[0])
    arrangements = [sorted(set(itertools.permutations(r))) for r in ranks]
    observed = [sum(r[j] for r in ranks) for j in range(k)]
    pairs = list(itertools.combinations(range(k), 2))
    count = 0
    exceed = dict.fromkeys(pairs, 0)
    total = 0
    for choice in itertools.product(*arrangements):
        sums = [sum(c[j] for c in choice) for j in range(k)]
        total += 1
        count += sum(x * x for x in sums) >= sum(x * x for x in observed)
        spread = max(sums) - min(sums)
        for a, b in pairs:
            exceed[(a, b)] += spread >= abs(observed[a] - observed[b])
    return count / total, [exceed[pair] / total for pair in pairs]


def test_friedman_and_nemenyi_equal_the_exhaustive_permutation_law() -> None:
    rng = np.random.default_rng(_SEED + 3)
    for _ in range(60):
        k, n = (3, int(rng.integers(2, 6))) if rng.random() < 0.7 else (4, 3)
        rows = [[Fraction(int(x), 2) for x in rng.integers(0, 6, k)] for _ in range(n)]
        got = friedman_test(rows, seed=0, draws=9_999)
        if all(len(set(row)) == 1 for row in rows):
            assert got.p is None and got.reason == "no_difference"
            continue
        p, pairwise = _enumerated_friedman(rows)
        assert got.n_draws is None
        assert got.p == pytest.approx(p, abs=1e-12)
        assert list(got.pairwise) == pytest.approx(pairwise, abs=1e-12)


def _descending_holm(p_values: list[float], alpha: float) -> list[bool]:
    order = sorted(range(len(p_values)), key=lambda i: (p_values[i], i))
    rejected = [False] * len(p_values)
    for position, index in enumerate(order):
        if p_values[index] <= alpha / (len(p_values) - position):
            rejected[index] = True
        else:
            break
    return rejected


def test_holm_adjusted_p_reject_exactly_what_the_descending_form_rejects() -> None:
    rng = np.random.default_rng(_SEED + 4)
    for _ in range(2_000):
        m = int(rng.integers(1, 9))
        ps = [
            float(x)
            for x in np.round(rng.beta(0.3, 1.0, m) * rng.choice([1.0, 0.05]), 4)
        ]
        alpha = float(rng.choice([0.01, 0.05, 0.10]))
        adjusted = holm_adjusted(ps)
        assert [a <= alpha for a in adjusted] == _descending_holm(ps, alpha)


@pytest.mark.parametrize(
    ("family_size", "expected"), [(1, 6), (2, 7), (25, 10), (26, 11), (720, 15)]
)
def test_required_units_is_ceil_of_one_plus_log2(
    family_size: int, expected: int
) -> None:
    assert required_units(family_size) == expected
    assert required_units(family_size) == math.ceil(1 + math.log2(family_size / 0.05))


def test_draws_make_the_smallest_holm_threshold_reachable() -> None:
    assert draws_for(0) == draws_for(2) == draws_for(500) == 9_999
    for m in (501, 1_000, 5_000):
        b = draws_for(m)
        assert b + 1 >= m / ALPHA and b > 9_999
