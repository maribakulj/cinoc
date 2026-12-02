"""S2b : niveau de SF en tirages (graine fixe 0, comme le produit), 40 000 jeux H0."""
import sys
import numpy as np
from scipy.stats import beta
from cinoc.evaluation.sign_flip import sign_flip

def cp(k, n):
    lo = 0.0 if k == 0 else float(beta.ppf(0.025, k, n - k + 1))
    hi = 1.0 if k == n else float(beta.ppf(0.975, k + 1, n - k))
    return lo, hi

units, reps, dseed = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
rng = np.random.default_rng(dseed)
ps = []
for _ in range(reps):
    x = rng.normal(0, 0.1, units)
    s = rng.choice([-1.0, 1.0], units)
    ps.append(sign_flip((s * x).tolist(), [1.0] * units, seed=0).p)
ps = np.array(ps)
for t in (0.05, 0.01, 0.005):
    k = int((ps <= t).sum())
    lo, hi = cp(k, reps)
    print(f"n={units} t={t}: {k}/{reps} = {k/reps:.4f}  CP95 [{lo:.4f}, {hi:.4f}]")
