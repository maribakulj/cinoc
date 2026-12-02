"""S13 : en tirages, l'IC publié est-il l'inversion de p̂(δ) = (N(δ)+1)/(B+1)
calculée sur la même matrice de signes (recalculée ici) ?"""
import numpy as np
from cinoc.evaluation.sign_flip import sign_flip
rng = np.random.default_rng(9)
bad = 0
for it in range(200):
    n = int(rng.integers(17, 40))
    e = rng.integers(-10, 20, n).astype(float); m = rng.integers(0, 200, n).astype(float); m[0] = max(m[0], 5)
    r = sign_flip(e, m, seed=3)
    S = 1 - 2 * np.random.Generator(np.random.PCG64(3)).integers(0, 2, size=(9999, n))
    def p(d):
        x = e - d * m
        return (np.sum(np.abs(S @ x) >= abs(x.sum())) + 1) / 10000
    for b, step in ((r.ci_low, -1), (r.ci_high, 1)):
        if b is None:
            ok = p(e.sum() / m.sum() + step * 1e3) > 0.05
        else:
            ok = p(b - step * 1e-9) > 0.05 and p(b + step * 1e-9) <= 0.05
        bad += not ok
print("bornes fausses :", bad, "/ 400")
