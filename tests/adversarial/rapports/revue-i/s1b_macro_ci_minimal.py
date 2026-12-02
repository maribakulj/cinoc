"""S1b : contre-exemple minimal, IC macro de SF (4 unités, n_u = 1).

4 unités : 2^4 = 16 vecteurs, needed = ⌊0,05·16⌋ + 1 = 1 ; le vecteur identité
(et son opposé) compte pour tout δ, donc p(δ) ≥ 1/16 > α partout : l'inversion
exacte est ]−∞, +∞[ (A3 : « IC non borné » si m_unités ≤ 5).
"""
from fractions import Fraction as F
import numpy as np
from cinoc.evaluation.sign_flip import sign_flip, _enumerated_signs

e = [F(-2, 15), F(9, 11), F(-5, 11), F(5, 22)]
ev = np.array([float(x) for x in e])
r = sign_flip(ev.tolist(), [1.0] * 4, seed=0)
print("sign_flip :", r)
s = _enumerated_signs(4)
a = s @ ev
print("identité : signs@ev − ev.sum() =", a[0] - ev.sum(), "; opposé : signs@ev + ev.sum() =", a[-1] + ev.sum())
print("attendu   : ci_low = None, ci_high = None (inversion non bornée)")
