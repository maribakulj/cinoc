"""SF : le changement de signe exact, p et IC par inversion (couche 3).

Procédure **validée** de l'inférence appariée (``CONTRATS.md`` § 2.1 d) : sous
H0 — A et B échangeables dans chaque **unité** (document, ou grappe déclarée) —
échanger A et B dans une unité change le signe de sa différence. Pour un
estimand de la forme ``Σ e_u / Σ n_u`` (Δ micro : e_u = e_A − e_B, n_u la
longueur de référence ; Δ macro : e_u la différence de scalaires, n_u = 1 ou le
nombre de documents), le modèle d'effet constant δ donne les unités
r_u(δ) = e_u − δ·n_u, et :

- ``p(δ)`` = P(|T*| ≥ |T|), T = Σ r_u(δ), T* = Σ ε_u·r_u(δ), ε tiré uniformément
  parmi les 2^n vecteurs de signes ; ``p`` = p(0) ;
- l'**IC** est l'inversion du même test, {δ : p(δ) > α}.

**Arithmétique exacte.** Les unités sont des rationnels (``Fraction`` : la
finalisation exacte de chaque statistique) ; elles sont mises au dénominateur
commun et SF travaille en **entiers** — δ ne change pas d'échelle. Aucune
tolérance flottante : deux sommes distinctes ne sont jamais confondues, deux
sommes égales le sont toujours. La seule opération flottante est la conversion
d'une borne rationnelle de l'IC (correctement arrondie).

**p.** Énumération des 2^n vecteurs si n ≤ 16 (``ENUMERATION_MAX`` unités, soit
2^16 vecteurs : p = k / 2^n, exacte) ; au-delà, B tirages d'un seul appel
``Generator(PCG64(seed)).integers(0, 2, size=(B, n))``, signe = 1 − 2·bit, sur
les unités **triées par id** (A10), et p = (k + 1)/(B + 1) où k compte les tirages
avec |T*| ≥ |T|. La matrice des signes n'est mise en cache que pour l'énumération :
jamais une matrice tirée.

**IC, sans balayage.** Pour un vecteur ε, |T*(δ)| ≥ |T(δ)| ⇔ f₁(δ)·f₂(δ) ≥ 0, avec
f₁ = (u_ε + v), f₂ = (u_ε − v), u_ε = A_ε − δ·C_ε (A_ε = Σ ε e, C_ε = Σ ε n) et
v = A − δ·C : deux fonctions affines, de pente −(C_ε + C) ≤ 0 et C − C_ε ≥ 0
(n_u ≥ 0). L'ensemble des δ où le vecteur ε « compte » est donc un **intervalle
fermé** [lo_ε, hi_ε] contenant δ̂ = A/C (là, T = 0) : ses bornes sont les deux
racines, éventuellement infinies quand C_ε = ±C. Le nombre de vecteurs qui comptent
en δ vaut #{lo_ε ≤ δ} à gauche de δ̂ et #{hi_ε ≥ δ} à droite : l'ensemble accepté
est d'un seul tenant, sa borne basse est le k-ième plus petit lo_ε, sa borne haute
le k-ième plus grand hi_ε (k : le plus petit compte dont la p dépasse α), et il
est borné, de chaque côté, si et seulement si la borne correspondante est finie —
exactement l'inversion de la p, sans la tabuler (couverture 0,942 sous effets
hétérogènes : une mesure, pas une preuve). Une unité à n_u = 0 et e_u ≠ 0 entre
dans la loi : le nombre d'unités n'est donc pas, à lui seul, une condition de
bornitude.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache

import numpy as np

from cinoc.evaluation.errors import EvaluationError

#: Au plus ce nombre d'unités, SF énumère ses 2^n échanges ; au-delà il tire.
ENUMERATION_MAX = 16

#: Tirages au moins : B = max(9 999, ⌈m/α⌉ − 1) (``draws_for``).
MIN_DRAWS = 9_999

#: Niveau des IC et de la décision de Holm.
ALPHA = 0.05


def draws_for(family_size: int, alpha: float = ALPHA) -> int:
    """B = max(9 999, ⌈m/α⌉ − 1) : B + 1 ≥ m/α pour que le plus petit seuil de
    Holm de la famille (α/m) reste atteignable par (k + 1)/(B + 1)."""
    needed = math.ceil(Fraction(family_size) / Fraction(alpha).limit_denominator(10**6))
    return max(MIN_DRAWS, needed - 1)


@lru_cache(maxsize=4)
def _enumerated_signs(n: int) -> np.ndarray:
    """Les 2^n vecteurs de signes ±1 (n ≤ ``ENUMERATION_MAX``), en ``int8``."""
    bits = (np.arange(2**n)[:, None] >> np.arange(n)) & 1
    return (1 - 2 * bits).astype(np.int8)


def _drawn_signs(n: int, seed: int, draws: int) -> np.ndarray:
    """B vecteurs de signes tirés d'un seul appel (``Generator(PCG64(seed))``).
    **Jamais en cache** : 9 999 × n entiers par jeu de graine retenus pour rien."""
    rng = np.random.Generator(np.random.PCG64(seed))
    return (1 - 2 * rng.integers(0, 2, size=(draws, n))).astype(np.int8)


@dataclass(frozen=True)
class SignFlip:
    """p et IC d'un SF ; ``None`` pour un côté de l'IC non borné.

    ``n_draws`` est ``None`` en énumération. ``p`` est celle de δ = 0.
    """

    p: float
    ci_low: float | None
    ci_high: float | None
    n_draws: int | None


#: Au-delà, les sommes d'entiers sortent de ce que ``int64`` et la conversion
#: flottante représentent exactement : SF passe aux entiers de Python.
_EXACT_FLOAT = 2**52


def _common_integers(
    e: Sequence[Fraction | int], n: Sequence[Fraction | int]
) -> tuple[list[int], list[int]]:
    """Les unités au dénominateur commun (δ = e/n ne change pas d'échelle)."""
    fe, fn = [Fraction(x) for x in e], [Fraction(x) for x in n]
    scale = math.lcm(*(x.denominator for x in (*fe, *fn)))
    return [int(x * scale) for x in fe], [int(x * scale) for x in fn]


def sign_flip(
    e: Sequence[Fraction | int],
    n: Sequence[Fraction | int],
    *,
    seed: int,
    draws: int = MIN_DRAWS,
    alpha: float = ALPHA,
) -> SignFlip:
    """p et IC exacts de SF pour les unités ``(e_u, n_u)`` (rationnels), **dans
    l'ordre donné** (triées par id par l'appelant). Exige n_u ≥ 0 et Σ n_u > 0."""
    units = len(e)
    if units == 0 or len(n) != units or any(x < 0 for x in n) or sum(n) <= 0:
        raise EvaluationError(
            "sign_flip : des unités alignées, n_u ≥ 0 de somme > 0 (le motif de "
            "non-estimabilité se décide avant l'appel)."
        )
    ev, nv = _common_integers(e, n)
    wide = max(sum(map(abs, ev)), sum(map(abs, nv))) >= _EXACT_FLOAT
    kind: type = object if wide else np.int64
    enumerated = units <= ENUMERATION_MAX
    signs = _enumerated_signs(units) if enumerated else _drawn_signs(units, seed, draws)
    signs = signs.astype(kind)
    a = signs @ np.array(ev, dtype=kind)
    c = signs @ np.array(nv, dtype=kind)
    total_e, total_n = sum(ev), sum(nv)
    counted = int(np.sum(np.asarray(np.abs(a) >= abs(total_e), dtype=bool)))
    rows = len(a)
    p = counted / rows if enumerated else (counted + 1) / (rows + 1)
    # Le plus petit nombre de vecteurs qui comptent pour que p(δ) > α.
    level = Fraction(alpha).limit_denominator(10**6)
    needed = int(level * rows) + 1 if enumerated else int(level * (rows + 1))
    lo, hi = _intervals(a, c, total_e, total_n)
    low = _kth(lo, needed, largest=False)
    high = _kth(hi, needed, largest=True)
    return SignFlip(
        p=p,
        ci_low=None if np.isinf(low) else float(low),
        ci_high=None if np.isinf(high) else float(high),
        n_draws=None if enumerated else rows,
    )


def _roots(num: np.ndarray, den: np.ndarray) -> np.ndarray:
    """num/den, correctement arrondi (NaN où den = 0) : entiers exacts en flottant
    (division IEEE) ou entiers de Python (division vraie arrondie)."""
    if num.dtype != object:
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.asarray(num / den)
    return np.array([x / y if y else np.nan for x, y in zip(num, den, strict=True)])


def _intervals(
    a: np.ndarray, c: np.ndarray, total_e: int, total_n: int
) -> tuple[np.ndarray, np.ndarray]:
    """Les bornes [lo_ε, hi_ε] des δ où chaque vecteur compte (voir le module)."""
    lo = np.full(a.shape, -np.inf)
    hi = np.full(a.shape, np.inf)
    num_plus, den_plus = a + total_e, c + total_n  # racine de f₁
    num_minus, den_minus = a - total_e, c - total_n  # racine de f₂
    root_plus = _roots(num_plus, den_plus)
    root_minus = _roots(num_minus, den_minus)
    nonzero_plus = np.asarray(den_plus != 0, dtype=bool)
    nonzero_minus = np.asarray(den_minus != 0, dtype=bool)
    generic = nonzero_plus & nonzero_minus
    lo[generic] = np.minimum(root_plus, root_minus)[generic]
    hi[generic] = np.maximum(root_plus, root_minus)[generic]
    # C_ε = C : f₂ est la constante A_ε − A ; f₁ décroît.
    flat = ~nonzero_minus
    positive = np.asarray(num_minus > 0, dtype=bool)
    negative = np.asarray(num_minus < 0, dtype=bool)
    up, down = flat & positive, flat & negative
    hi[up] = root_plus[up]
    lo[down] = root_plus[down]
    # C_ε = −C : f₁ est la constante A_ε + A ; f₂ croît.
    flat = ~nonzero_plus
    positive = np.asarray(num_plus > 0, dtype=bool)
    negative = np.asarray(num_plus < 0, dtype=bool)
    up, down = flat & positive, flat & negative
    lo[up] = root_minus[up]
    hi[down] = root_minus[down]
    return lo, hi


def _kth(values: np.ndarray, k: int, *, largest: bool) -> float:
    """Le k-ième plus petit (ou plus grand) de ``values`` ; infini si k ≤ 0 ou
    k > len(values) (tout δ est accepté, ou aucun vecteur ne suffit)."""
    if k <= 0 or k > len(values):
        return float(np.inf if largest else -np.inf)
    index = len(values) - k if largest else k - 1
    return float(np.partition(values, index)[index])


__all__ = [
    "ALPHA",
    "ENUMERATION_MAX",
    "MIN_DRAWS",
    "SignFlip",
    "draws_for",
    "sign_flip",
]
