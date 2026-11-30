"""Oracle **exact** de SF (``Fraction`` et entiers), pour la contre-expertise de la
tranche I (``CONTRATS.md`` § 2.1 d, « Après la contre-expertise de `5284a00` »).

Porté de ``revue-i/s/oracle_sf.py`` (scripts de la revue), réécrit en entiers : les
unités ``(e_u, n_u)`` sont des ``Fraction``, p(δ) = #{ε : |Σ ε r_u(δ)| ≥ |Σ r_u(δ)|}
/ 2^n avec r_u(δ) = e_u − δ·n_u, **sans aucune tolérance flottante** ; l'IC est
l'inversion {δ : p(δ) > 1/20}, évaluée aux racines exactes de |T*_ε(δ)| = |T(δ)|
et entre elles. N'importe rien de ``cinoc``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from fractions import Fraction
from functools import cache

import numpy as np

ALPHA = Fraction(1, 20)


@cache
def _signes(n: int) -> np.ndarray:
    """Les 2^n vecteurs ±1, en objets Python (arithmétique entière exacte)."""
    bits = (np.arange(2**n)[:, None] >> np.arange(n)) & 1
    return (1 - 2 * bits).astype(object)


def _entiers(valeurs: Sequence[Fraction]) -> np.ndarray:
    commun = math.lcm(*(v.denominator for v in valeurs)) if valeurs else 1
    return np.array([int(v * commun) for v in valeurs], dtype=object)


def compte(e: Sequence[Fraction], n: Sequence[Fraction], delta: Fraction) -> int:
    """#{ε : |Σ ε r| ≥ |Σ r|}, r_u = e_u − δ·n_u, en entiers."""
    r = _entiers([Fraction(a) - delta * Fraction(b) for a, b in zip(e, n, strict=True)])
    total = abs(sum(r))
    return int(np.sum(np.abs(_signes(len(r)) @ r) >= total))


def p_exact(
    e: Sequence[Fraction], n: Sequence[Fraction], delta: Fraction = Fraction(0)
) -> Fraction:
    return Fraction(compte(e, n, delta), 2 ** len(e))


def _racines(e: Sequence[Fraction], n: Sequence[Fraction]) -> list[Fraction]:
    """Les δ où |T*_ε(δ)| = |T(δ)| pour un ε : racines de f₁ = (A_ε − δC_ε) + (A − δC)
    et de f₂ = (A_ε − δC_ε) − (A − δC)."""
    a_tot, c_tot = sum(e, Fraction(0)), sum(n, Fraction(0))
    racines: set[Fraction] = set()
    for signes in _signes(len(e)):
        a_e = sum((int(s) * x for s, x in zip(signes, e, strict=True)), Fraction(0))
        c_e = sum((int(s) * x for s, x in zip(signes, n, strict=True)), Fraction(0))
        for num, den in ((a_e + a_tot, c_e + c_tot), (a_e - a_tot, c_e - c_tot)):
            if den != 0:
                racines.add(Fraction(num) / den)
    return sorted(racines)


def ci_exact(
    e: Sequence[Fraction], n: Sequence[Fraction], alpha: Fraction = ALPHA
) -> tuple[Fraction | None, Fraction | None, int]:
    """``(bas, haut, morceaux)`` de {δ : p(δ) > α} ; ``None`` = non borné ;
    ``morceaux`` = nombre de morceaux disjoints (1 : d'un seul tenant)."""
    e = [Fraction(x) for x in e]
    n = [Fraction(x) for x in n]
    points = _racines(e, n) or [sum(e, Fraction(0)) / sum(n, Fraction(0))]
    regions: list[tuple[Fraction | None, Fraction | None, Fraction, bool]] = [
        (None, points[0], points[0] - 1 - abs(points[0]), False)
    ]
    for i, x in enumerate(points):
        regions.append((x, x, x, True))
        if i + 1 < len(points):
            regions.append((x, points[i + 1], (x + points[i + 1]) / 2, False))
    regions.append((points[-1], None, points[-1] + 1 + abs(points[-1]), False))
    morceaux: list[list[Fraction | None]] = []
    precedent_accepte = False
    for gauche, droite, test, _ponctuel in regions:
        accepte = p_exact(e, n, test) > alpha
        if accepte and not precedent_accepte:
            morceaux.append([gauche, droite])
        elif accepte:
            morceaux[-1][1] = droite
        precedent_accepte = accepte
    if not morceaux:
        return None, None, 0
    return morceaux[0][0], morceaux[-1][1], len(morceaux)
