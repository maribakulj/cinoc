"""S1c : incohérence p ↔ IC de SF macro (énumération, n = 10, n_u = 1).

Cherche un jeu où « 0 ∈ IC » ≠ « p(0) > α » (A3 : IC cohérent avec p), et
recalcule l'IC exact en Fraction (oracle_sf) sur les valeurs flottantes exactes.
"""
import numpy as np
from fractions import Fraction as F
from oracle_sf import ci_exact, p_exact, signs
from cinoc.evaluation.sign_flip import sign_flip

rng = np.random.default_rng(2)
for it in range(20000):
    x = rng.normal(0, 0.1, 10)
    e = rng.choice([-1.0, 1.0], 10) * x
    r = sign_flip(e.tolist(), [1.0] * 10, seed=0)
    inside = (r.ci_low is None or r.ci_low <= 0) and (r.ci_high is None or r.ci_high >= 0)
    if inside != (r.p > 0.05):
        print("jeu n°", it, "e =", e.tolist())
        print("sign_flip :", r, "; 0 ∈ IC :", inside, "; p > α :", r.p > 0.05)
        ef = [F(v) for v in e]
        S = signs(10)
        print("oracle exact (Fraction des flottants) : p(0) =", float(p_exact(ef, [F(1)]*10, F(0), S)))
        print("   IC exact :", [(None if lo is None else float(lo), lc, None if hi is None else float(hi), hc) for lo, lc, hi, hc in ci_exact(ef, [1]*10, S=S)])
        break
