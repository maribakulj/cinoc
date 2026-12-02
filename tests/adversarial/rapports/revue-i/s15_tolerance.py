"""S15 : la tolérance 1e-9·Σ|e| de p(0) compte comme ex æquo des sommes distinctes."""
from fractions import Fraction as F
from oracle_sf import p_exact, signs
from cinoc.evaluation.sign_flip import sign_flip
e = [1e-10, 0.5, 0.5]
print("code  :", sign_flip(e, [1.0] * 3, seed=0).p)
print("exact :", float(p_exact([F(x) for x in e], [F(1)] * 3, F(0), signs(3))))
