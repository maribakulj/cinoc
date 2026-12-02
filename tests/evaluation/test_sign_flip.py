"""SF (changement de signe exact) et analyses de rangs : les cas limites que la
parité à scipy (``test_inference_scipy_parity``) ne couvre pas."""

from __future__ import annotations

from fractions import Fraction

import numpy as np
import pytest

from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.rank_tests import friedman_test, wilcoxon_test
from cinoc.evaluation.sign_flip import MIN_DRAWS, sign_flip


def test_a_unanimous_effect_has_p_two_to_the_one_minus_n() -> None:
    """A pire dans chacune des n unités : le plus petit p que SF puisse rendre."""
    for n in (3, 6, 10):
        result = sign_flip([4.0] * n, [100.0] * n, seed=0)
        assert result.p == pytest.approx(2.0 ** (1 - n))


def test_five_units_never_bound_the_interval_and_six_can() -> None:
    """Cinq unités à n_u > 0 ne bornent l'IC d'aucun côté ; six peuvent le borner (un
    IC est borné ssi l'inversion le borne : il n'y a pas d'autre règle)."""
    five = sign_flip([4.0, 5.0, 6.0, 7.0, 8.0], [100.0] * 5, seed=0)
    assert five.p == pytest.approx(0.0625)
    assert five.ci_low is None and five.ci_high is None
    six = sign_flip([4.0, 5.0, 6.0, 7.0, 8.0, 9.0], [100.0] * 6, seed=0)
    assert six.ci_low is not None and six.ci_high is not None
    assert six.ci_low < 6.5 / 100 < six.ci_high


def test_the_interval_contains_the_point_estimate_and_is_one_piece() -> None:
    rng = np.random.default_rng(7)
    for _ in range(30):
        n = int(rng.integers(6, 12))
        e = rng.integers(-4, 12, n).astype(float)
        sizes = rng.integers(30, 120, n).astype(float)
        result = sign_flip(e, sizes, seed=0)
        point = float(e.sum() / sizes.sum())
        if result.ci_low is not None:
            assert result.ci_low <= point
        if result.ci_high is not None:
            assert point <= result.ci_high


def test_beyond_sixteen_units_the_draws_are_reproduced_from_the_seed() -> None:
    rng = np.random.default_rng(3)
    e = rng.integers(-5, 12, 20).astype(float)
    sizes = rng.integers(40, 160, 20).astype(float)
    first = sign_flip(e, sizes, seed=7)
    again = sign_flip(e, sizes, seed=7)
    other = sign_flip(e, sizes, seed=8)
    assert first == again and first.n_draws == MIN_DRAWS
    assert other.p != first.p
    # p = (k + 1)/(B + 1) : un multiple de 1/(B + 1).
    scaled = first.p * (MIN_DRAWS + 1)
    assert scaled == pytest.approx(round(scaled))


def test_sign_flip_refuses_what_has_no_denominator() -> None:
    for bad in (([], []), ([1.0], [0.0]), ([1.0, 2.0], [1.0]), ([1.0], [-1.0])):
        with pytest.raises(EvaluationError):
            sign_flip(*bad, seed=0)


def test_wilcoxon_edge_cases() -> None:
    empty = wilcoxon_test([], seed=0, draws=9_999)
    assert (empty.p, empty.reason, empty.n_documents) == (None, "empty_support", 0)
    zeros = wilcoxon_test([Fraction(0)] * 4, seed=0, draws=9_999)
    assert (zeros.p, zeros.reason, zeros.n_nonzero) == (None, "no_difference", 0)
    one = wilcoxon_test([Fraction(0), Fraction(1, 3)], seed=0, draws=9_999)
    assert one.p == 1.0 and one.n_nonzero == 1  # deux signes équiprobables


def test_wilcoxon_exact_ties_are_not_broken_by_floats() -> None:
    """±1/10 donnent le même rang en ``Fraction`` : p = 1 ; en flottants, 0,3203."""
    tenth = [Fraction(1, 10) * (1 if i % 2 else -1) for i in range(10)]
    assert wilcoxon_test(tenth, seed=0, draws=9_999).p == pytest.approx(1.0)


def test_friedman_without_any_difference_is_not_computed() -> None:
    same = [[Fraction(1), Fraction(1), Fraction(1)]] * 5
    result = friedman_test(same, seed=0, draws=9_999)
    assert (result.p, result.reason) == (None, "no_difference")
    assert friedman_test([], seed=0, draws=9_999).reason == "empty_support"


def test_friedman_draws_are_reproducible_and_published() -> None:
    rng = np.random.default_rng(1)
    rows = [[Fraction(int(x)) for x in rng.integers(0, 9, 4)] for _ in range(9)]
    first = friedman_test(rows, seed=4, draws=9_999)  # 24^9 permutations : tirées
    assert first.n_draws == 9_999
    assert first == friedman_test(rows, seed=4, draws=9_999)
    assert len(first.pairwise) == 6 and len(first.mean_ranks) == 4


def test_wide_integers_give_the_same_answer_as_scaled_down_ones() -> None:
    """Au-delà de 2^52, SF passe aux entiers de Python : le résultat ne dépend pas du
    chemin (δ = e/n est invariant par changement d'échelle)."""
    e = [Fraction(3, 7), Fraction(-2, 11), Fraction(5, 13), Fraction(1, 3)]
    n = [Fraction(1)] * 4
    big = 10**18
    narrow = sign_flip(e, n, seed=0)
    wide = sign_flip([x * big for x in e], [x * big for x in n], seed=0)
    assert wide == narrow


def test_no_rejection_possible_follows_the_minimal_p() -> None:
    from cinoc.evaluation.inference import no_rejection_possible

    # p minimale 2^(1 − n) contre α/m = 1/(20 m)
    assert no_rejection_possible(5, 1) and not no_rejection_possible(6, 1)
    assert no_rejection_possible(10, 26) and not no_rejection_possible(10, 25)
    assert no_rejection_possible(0, 1)  # aucune unité à différence non nulle
