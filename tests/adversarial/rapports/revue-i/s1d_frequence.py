"""S1d : fréquence du déclencheur (vecteur identité ou opposé dont l'intervalle
n'est pas ]−∞, +∞[) sur des Δ macro réalistes : CER par page k/n, n ∈ [800, 1300]."""
import numpy as np
from fractions import Fraction as F
from cinoc.evaluation.sign_flip import _enumerated_signs, _intervals
rng = np.random.default_rng(0)
for units in (5, 10, 16):
    hit = 0
    for _ in range(2000):
        n = rng.integers(800, 1300, units)
        d = [F(int(rng.binomial(x, .3)), int(x)) - F(int(rng.binomial(x, .25)), int(x)) for x in n]
        ev = np.array([float(v) for v in d]); nv = np.ones(units)
        s = _enumerated_signs(units); a, c = s @ ev, s @ nv
        lo, hi = _intervals(a, c, float(ev.sum()), float(nv.sum()))
        hit += not (np.isinf(lo[0]) and np.isinf(hi[0]) and np.isinf(lo[-1]) and np.isinf(hi[-1]))
    print(f"{units} unités : identité/opposé tronqués dans {hit}/2000 jeux")
