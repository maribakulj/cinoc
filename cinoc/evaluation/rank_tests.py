"""Analyses de rangs par permutation : Wilcoxon, Friedman, Nemenyi (couche 3).

Procédure **validée** (``CONTRATS.md`` § 2.1 d, A5, B5), **distincte** des tests
du micro et du macro : la p est une loi de permutation **exacte** sous H0
d'échangeabilité — jamais l'approximation du χ² ni le ``method="auto"`` de scipy,
qui change de loi selon n, les zéros et les ex æquo. Les rangs se calculent sur
des ``Fraction`` : deux différences exactement égales (±1/10) ont le même rang,
ce que les flottants (0,09999999999999998 et 0,1) défont.

- **Wilcoxon** (une paire, D^M_AB) : ``scipy.stats.wilcoxon(zero_method="wilcox",
  method=PermutationMethod(…))``. Les différences nulles sont retirées avant
  l'énumération (2^n_total sinon) ; la loi est énumérée si 2^n_nonnulles ≤ 2^16
  (``PermutationMethod(n_resamples=np.inf)``), sinon tirée par
  ``PermutationMethod(n_resamples=B, rng=Generator(PCG64(seed)))`` sur l'échantillon
  complet (zéros en place : coût B × n_total, linéaire).
  Seuls les **rangs signés** (des demi-entiers, exacts en flottant) sont passés à
  scipy : il y retrouve les ex æquo que la ``Fraction`` a décidés.
- **Friedman** (k ≥ 3 pipelines, D^M_F) : permutation des rangs **dans chaque
  document** ; critère Σ_j R_j² (monotone en Q de Friedman à ex æquo fixés).
  Énumérée si (k!)^n ≤ 2^16, sinon B tirages de ``Generator(PCG64(seed))``.
- **Nemenyi** : la loi du même tirage, pour max_{a<b} |R_a − R_b| (l'étendue des
  sommes de rangs) ; la p d'une paire est P(max ≥ |R_a − R_b| observé).

Variance nulle (aucune différence non nulle ; tous les pipelines égaux dans tous
les documents) → « non calculé », avec son motif, jamais une erreur.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

import numpy as np
from scipy import stats  # type: ignore[import-untyped]

from cinoc.evaluation.sign_flip import ENUMERATION_MAX

#: Pourquoi une analyse de rangs n'est pas calculée.
NotComputed = Literal["no_difference", "empty_support"]

#: Lots de tirages de Friedman : mémoire bornée quelle que soit la taille du corpus.
_BATCH_ELEMENTS = 1 << 20


@dataclass(frozen=True)
class RankResult:
    """Le résultat d'une analyse de rangs, ou le motif de son absence."""

    p: float | None
    reason: NotComputed | None
    n_documents: int
    #: Wilcoxon : différences non nulles ; Friedman : ``None``.
    n_nonzero: int | None = None
    #: Tirages (``None`` : p énumérée, exacte).
    n_draws: int | None = None
    #: Friedman : rang moyen de chaque pipeline, dans l'ordre des colonnes.
    mean_ranks: tuple[float, ...] = ()
    #: Nemenyi : p de chaque paire (a < b par indice de colonne), en ordre
    #: ``itertools.combinations``.
    pairwise: tuple[float, ...] = ()


def mid_ranks(values: Sequence[Fraction]) -> list[Fraction]:
    """Rangs moyens (ex æquo exacts) de ``values``, sur ``Fraction``."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [Fraction(0)] * len(values)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and values[order[end + 1]] == values[order[start]]:
            end += 1
        mean = Fraction(start + end + 2, 2)
        for position in range(start, end + 1):
            ranks[order[position]] = mean
        start = end + 1
    return ranks


def wilcoxon_test(
    differences: Sequence[Fraction], *, seed: int, draws: int
) -> RankResult:
    """Wilcoxon signé-rangs de ``differences`` (A − B par document de D^M_AB)."""
    nonzero = [d for d in differences if d != 0]
    if not differences:
        return RankResult(None, "empty_support", 0, 0)
    if not nonzero:
        return RankResult(None, "no_difference", len(differences), 0)
    if len(nonzero) == 1:
        # Deux signes équiprobables, la statistique y vaut 0 ou 1 : |S − 1/2| ≥ 1/2
        # dans les deux cas, p = 1 exactement (scipy refuse un échantillon d'un).
        return RankResult(1.0, None, len(differences), 1)
    ranks = iter(mid_ranks([abs(d) for d in nonzero]))
    enumerated = len(nonzero) <= ENUMERATION_MAX
    if enumerated:
        # Les zéros sont **retirés avant** l'énumération : scipy les écarterait lui-même
        # (``zero_method="wilcox"``), mais ``PermutationMethod(n_resamples=inf)``
        # énumère alors 2^n_total vecteurs, zéros compris. La loi sous H0 ne dépend que
        # des non-nulles, la p est inchangée.
        signed = np.array(
            [
                float(r) * (1 if d > 0 else -1)
                for d, r in zip(nonzero, ranks, strict=True)
            ]
        )
        method = stats.PermutationMethod(n_resamples=np.inf)
    else:
        # Tirage : coût B × n_total, linéaire. Les zéros restent à leur place (valeur
        # 0), le tirage suit la longueur et l'ordre de l'échantillon (M2 : la p tirée
        # est l'appel de scipy sur les différences dans l'ordre des ids).
        signed = np.array(
            [
                0.0 if d == 0 else float(next(ranks)) * (1 if d > 0 else -1)
                for d in differences
            ]
        )
        method = stats.PermutationMethod(
            n_resamples=draws, rng=np.random.Generator(np.random.PCG64(seed))
        )
    p = float(stats.wilcoxon(signed, zero_method="wilcox", method=method).pvalue)
    return RankResult(
        min(1.0, max(0.0, p)),
        None,
        len(differences),
        len(nonzero),
        None if enumerated else draws,
    )


def friedman_test(
    rows: Sequence[Sequence[Fraction]], *, seed: int, draws: int
) -> RankResult:
    """Friedman et Nemenyi de ``rows`` (un document par ligne, un pipeline par
    colonne), par permutation des rangs dans chaque ligne."""
    n = len(rows)
    if n == 0:
        return RankResult(None, "empty_support", 0)
    k = len(rows[0])
    if all(len(set(row)) == 1 for row in rows):
        return RankResult(None, "no_difference", n)
    # Rangs doublés : des entiers (les rangs moyens sont des demi-entiers).
    ranks = np.array(
        [[int(2 * r) for r in mid_ranks(list(row))] for row in rows], dtype=np.int64
    )
    observed = ranks.sum(axis=0)
    pairs = list(itertools.combinations(range(k), 2))
    enumerated = math.factorial(k) ** n <= 2**ENUMERATION_MAX
    null = _enumerated_sums(ranks) if enumerated else _drawn_sums(ranks, seed, draws)
    criterion = (null.astype(np.float64) ** 2).sum(axis=1)
    spread = null.max(axis=1) - null.min(axis=1)
    observed_criterion = float((observed.astype(np.float64) ** 2).sum())

    def probability(count: int) -> float:
        return count / len(null) if enumerated else (count + 1) / (len(null) + 1)

    return RankResult(
        probability(int(np.sum(criterion >= observed_criterion))),
        None,
        n,
        None,
        None if enumerated else draws,
        tuple(float(Fraction(int(r), 2 * n)) for r in observed),
        tuple(
            probability(int(np.sum(spread >= abs(observed[a] - observed[b]))))
            for a, b in pairs
        ),
    )


def _enumerated_sums(ranks: np.ndarray) -> np.ndarray:
    """Les sommes de rangs de **chaque** arrangement des rangs de chaque ligne
    (arrangements distincts : deux pipelines aux rangs égaux ne s'échangent pas
    deux fois) — au plus (k!)^n lignes."""
    k = ranks.shape[1]
    sums = np.zeros((1, k), dtype=np.int64)
    for row in ranks:
        arrangements = np.array(sorted(set(itertools.permutations(row.tolist()))))
        sums = (sums[:, None, :] + arrangements[None, :, :]).reshape(-1, k)
    return sums


def _drawn_sums(ranks: np.ndarray, seed: int, draws: int) -> np.ndarray:
    """``draws`` sommes de rangs après permutation indépendante de chaque ligne, tirées
    de ``Generator(PCG64(seed))`` par lots de taille fixée (reproductible)."""
    rng = np.random.Generator(np.random.PCG64(seed))
    n, k = ranks.shape
    batch = max(1, _BATCH_ELEMENTS // (n * k))
    chunks = []
    for start in range(0, draws, batch):
        size = min(batch, draws - start)
        shuffled = rng.permuted(np.broadcast_to(ranks, (size, n, k)).copy(), axis=2)
        chunks.append(shuffled.sum(axis=1))
    return np.concatenate(chunks)


__all__ = [
    "NotComputed",
    "RankResult",
    "friedman_test",
    "mid_ranks",
    "wilcoxon_test",
]
