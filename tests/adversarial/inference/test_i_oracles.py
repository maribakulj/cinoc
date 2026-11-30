"""Tranche I · les oracles des tests rouges, vérifiés contre scipy.

Ces tests sont **verts dès aujourd'hui** : ils ne touchent pas Cinoc. Ils
établissent que les oracles écrits dans ``_inference`` (énumération des
échanges de signe, inversion, permutation de rangs sur ``Fraction``, Holm à la
main) disent la même chose que ``scipy`` (``permutation_test``, ``wilcoxon`` avec
``PermutationMethod``) et que l'exemple chiffré de ``CONTRATS.md`` § 2.1 d
(« m ≤ 25 pour n₀ = 10 »). Un test rouge de la tranche ne peut donc pas l'être
à cause d'un oracle faux.
"""

from __future__ import annotations

import math
from fractions import Fraction

import numpy as np
import pytest
from scipy import stats

from tests.adversarial.inference._inference import (
    ALPHA,
    friedman_exact,
    holm,
    ic_sf,
    n0_requis,
    nemenyi_exact,
    p_sf,
    p_sf_grand_n,
    p_tirages,
    wilcoxon_exact,
)

pytestmark = pytest.mark.tranche("I")


def _scipy_sf(r: np.ndarray) -> float:
    """p de changement de signe de scipy : l'échange de A et B dans chaque unité
    (``permutation_type="samples"``) sur la statistique Σ(a − b), exacte."""
    a, b = (r + 1000.0) / 2.0, (1000.0 - r) / 2.0  # a − b = r

    def statistique(x: np.ndarray, y: np.ndarray, axis: int) -> np.ndarray:
        return np.asarray((x - y).sum(axis=axis))

    resultat = stats.permutation_test(
        (a, b),
        statistique,
        permutation_type="samples",
        n_resamples=np.inf,
        alternative="two-sided",
        vectorized=True,
    )
    return float(resultat.pvalue)


@pytest.mark.parametrize("graine", range(6))
def test_oracle_sf__egal_au_test_de_permutation_de_scipy(graine: int) -> None:
    rng = np.random.default_rng(graine)
    r = rng.integers(-6, 9, 9).astype(float)
    assert p_sf(r) == pytest.approx(_scipy_sf(r), abs=1e-12)


def test_oracle_ic_sf__egal_a_un_balayage_fin_de_scipy() -> None:
    """L'IC par inversion énuméré = les bornes d'un balayage de δ où p(δ) est
    celle de scipy (à la finesse de la grille près)."""
    rng = np.random.default_rng(4)
    n = rng.integers(40, 120, 7).astype(float)
    e = rng.integers(-3, 9, 7).astype(float)
    bas, haut = ic_sf(e, n)
    grille = np.linspace(-0.3, 0.5, 1601)  # pas 5·10⁻⁴
    acceptes = [d for d in grille if _scipy_sf(e - d * n) > ALPHA]
    assert min(acceptes) == pytest.approx(bas, abs=1e-3)
    assert max(acceptes) == pytest.approx(haut, abs=1e-3)


@pytest.mark.parametrize("graine", range(5))
def test_oracle_wilcoxon__egal_a_scipy_permutation_explicite(graine: int) -> None:
    """Zéros écartés (``wilcox``), ex æquo en rangs moyens, énumération exacte."""
    rng = np.random.default_rng(graine)
    d = rng.choice([-3, -2, -1, 0, 0, 1, 1, 2, 3, 4], 13) / 10
    differences = [Fraction(int(round(x * 10)), 10) for x in d]
    attendu = stats.wilcoxon(
        d,
        zero_method="wilcox",
        method=stats.PermutationMethod(n_resamples=np.inf),
    ).pvalue
    assert wilcoxon_exact(differences) == pytest.approx(float(attendu), abs=1e-12)


def test_oracle_friedman__egal_a_la_permutation_des_rangs_de_scipy() -> None:
    """Permutation des rangs dans chaque bloc (k = 3, 4 blocs, un ex æquo) : le
    critère Σ R_j² classe comme la statistique de Friedman de scipy."""
    lignes = [[3, 1, 2], [1, 2, 3], [2, 1, 3], [3, 2, 2]]
    colonnes = [[float(ligne[j]) for ligne in lignes] for j in range(3)]
    attendu = stats.permutation_test(
        colonnes,
        lambda *x, axis: stats.friedmanchisquare(*x, axis=axis).statistic,
        permutation_type="samples",
        n_resamples=np.inf,
        alternative="greater",
        vectorized=True,
    ).pvalue
    assert friedman_exact([[Fraction(x) for x in ligne] for ligne in lignes]) == (
        pytest.approx(float(attendu), abs=1e-12)
    )


def test_oracle_holm__exemple_de_la_main() -> None:
    """p = (0,01 ; 0,04 ; 0,03 ; 0,005), m = 4 : triées 0,005 < 0,01 < 0,03 <
    0,04 ; 4·0,005 = 0,02 ; 3·0,01 = 0,03 ; 2·0,03 = 0,06 ; 1·0,04 = 0,04 → le
    maximum courant impose 0,06."""
    assert holm([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])


def test_oracle_n0__exemple_du_contrat() -> None:
    """§ 2.1 d : avec 10 unités, un rejet n'est possible que si m ≤ 25
    (2^(1 − 10)·m ≤ α) ; n₀ requis = ⌈1 + log₂(m/α)⌉."""
    assert n0_requis(25) == 10 and n0_requis(26) == 11
    assert 25 * 2.0 ** (1 - 10) < ALPHA <= 26 * 2.0 ** (1 - 10)
    assert math.isclose(n0_requis(1), 6)


def test_oracle_tirages__proche_de_la_p_exacte_et_deterministe() -> None:
    """``p_tirages`` (PCG64, B = 9 999) estime la p exacte à l'erreur Monte-Carlo
    près et se rejoue à l'identique ; une autre graine donne un autre flux."""
    rng = np.random.default_rng(2)
    e = rng.integers(-5, 12, 20).astype(float)
    exacte = p_sf_grand_n(e)
    tiree = p_tirages(e, 7)
    assert abs(tiree - exacte) <= 5 * math.sqrt(exacte * (1 - exacte) / 9999)
    assert p_tirages(e, 7) == tiree and p_tirages(e, 8) != tiree


def test_oracle_nemenyi__p_de_la_paire_au_plus_grand_ecart_egale_la_p_du_maximum() -> (
    None
):
    """La paire d'écart de rangs maximal a la plus petite p de Nemenyi, et les p
    sont dans [1/(k!)^n, 1] (énumération exhaustive, k = 3, n = 4)."""
    lignes = [
        [Fraction(x) for x in ligne]
        for ligne in ([1, 3, 2], [1, 2, 3], [2, 3, 1], [1, 3, 2])
    ]
    p = nemenyi_exact(lignes)
    sommes = [sum(ligne[j] for ligne in lignes) for j in range(3)]
    ecart = {(a, b): abs(sommes[a] - sommes[b]) for a, b in p}
    plus_grand = max(ecart, key=lambda c: ecart[c])
    assert p[plus_grand] == min(p.values())
    assert all(1 / 6**4 <= v <= 1 for v in p.values())
