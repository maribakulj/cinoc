"""Oracle indépendant de SF (Fraction, énumération) : p(δ) et IC {δ : p(δ) > α}.

N'importe rien de cinoc. Utilisé par les scripts de comparaison.
"""
from __future__ import annotations

import itertools
from fractions import Fraction as F

ALPHA = F(1, 20)


def signs(n):
    return list(itertools.product((1, -1), repeat=n))


def count(e, n, delta, S):
    """#{ε : |Σ ε r| ≥ |Σ r|}, r_u = e_u − δ n_u, exact."""
    r = [ei - delta * ni for ei, ni in zip(e, n)]
    t = abs(sum(r))
    return sum(1 for s in S if abs(sum(si * ri for si, ri in zip(s, r))) >= t)


def p_exact(e, n, delta=F(0), S=None):
    S = S or signs(len(e))
    return F(count(e, n, delta, S), len(S))


def breakpoints(e, n, S):
    """Tous les δ où |T*(δ)| = |T(δ)| pour un ε non trivial (racines exactes)."""
    A, C = sum(e), sum(n)
    pts = set()
    for s in S:
        Ae = sum(si * ei for si, ei in zip(s, e))
        Ce = sum(si * ni for si, ni in zip(s, n))
        for num, den in ((Ae + A, Ce + C), (Ae - A, Ce - C)):
            if den != 0:
                pts.add(F(num) / F(den))
    return sorted(pts)


def ci_exact(e, n, alpha=ALPHA, S=None):
    """Ensemble accepté exact {δ : p(δ) > α}, en morceaux
    (lo, lo_fermé, hi, hi_fermé) ; None = infini."""
    S = S or signs(len(e))
    e = [F(x) for x in e]
    n = [F(x) for x in n]
    pts = breakpoints(e, n, S) or [sum(e) / sum(n)]
    seq = [("left", pts[0] - 1 - abs(pts[0]), None, pts[0])]
    for i, x in enumerate(pts):
        seq.append(("pt", x, x, x))
        if i + 1 < len(pts):
            seq.append(("mid", (x + pts[i + 1]) / 2, x, pts[i + 1]))
    seq.append(("right", pts[-1] + 1 + abs(pts[-1]), pts[-1], None))
    pieces, cur = [], None
    for kind, x, left, right in seq:
        ok = F(count(e, n, x, S), len(S)) > alpha
        if ok:
            if cur is None:
                cur = [left if kind != "pt" else x, kind == "pt", None, None]
            cur[2], cur[3] = (right if kind != "pt" else x), kind == "pt"
        elif cur is not None:
            pieces.append(tuple(cur)); cur = None
    if cur is not None:
        pieces.append(tuple(cur))
    return pieces
