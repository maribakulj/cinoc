"""S16 : (a) cohérence p ↔ IC (0 ∈ IC ⇔ p > α) sur des milliers de cas macro
rationnels réalistes et micro ; (b) invariance d'échelle : (K·e, K·n) avec K tel
que Σ dépasse 2^52 (chemin entiers Python) donne p et IC identiques au chemin
int64 ; (c) bord 2^52 ; (d) coût du chemin objet (macro, lcm énorme)."""
import time
from fractions import Fraction as F
import numpy as np
from cinoc.evaluation.sign_flip import sign_flip

rng = np.random.default_rng(42)
bad = tot = 0
for it in range(3000):
    u = int(rng.integers(2, 25))
    if it % 2:
        n = rng.integers(200, 1300, u)
        e = [F(int(rng.binomial(x, .3)), int(x)) - F(int(rng.binomial(x, .27)), int(x)) for x in n]
        nn = [F(1)] * u
    else:
        nn = [F(int(x)) for x in rng.integers(0, 300, u)]; nn[0] = F(50)
        e = [F(int(x)) for x in rng.integers(-15, 15, u)]
    r = sign_flip(e, nn, seed=1)
    inside = (r.ci_low is None or r.ci_low <= 0) and (r.ci_high is None or r.ci_high >= 0)
    tot += 1
    bad += inside != (r.p > 0.05)
print(f"(a) incohérences p/IC : {bad}/{tot}")

bad = 0
for it in range(300):
    u = int(rng.integers(3, 20))
    e = [int(x) for x in rng.integers(-30, 30, u)]; n = [int(x) for x in rng.integers(0, 200, u)]; n[0] = 7
    r1 = sign_flip(e, n, seed=2)
    K = 2**60 + 1
    r2 = sign_flip([x * K for x in e], [x * K for x in n], seed=2)
    r3 = sign_flip([F(x, K) for x in e], [F(x, K) for x in n], seed=2)
    bad += not (r1 == r2 == r3)
print(f"(b) échelle 2^60 (entiers Python) : différences {bad}/300")

# (c) bord : Σ|e| juste sous et juste au-dessus de 2^52
for total in (2**52 - 3, 2**52 + 3):
    e = [total // 2, -(total - total // 2) + 1, 1, 0, 2]
    n = [1, 1, 1, 1, 1]
    ra = sign_flip(e, n, seed=0)
    rb = sign_flip([F(x) for x in e], [F(x) for x in n], seed=0)
    print("(c) Σ|e| ≈", total, ra)
t = time.perf_counter()
for units in (16, 37, 200):
    n = rng.integers(800, 1300, units)
    e = [F(int(rng.binomial(x, .3)), int(x)) - F(int(rng.binomial(x, .27)), int(x)) for x in n]
    t = time.perf_counter(); r = sign_flip(e, [F(1)] * units, seed=0); dt = time.perf_counter() - t
    import math
    scale = math.lcm(*(x.denominator for x in e))
    print(f"(d) macro {units} unités : lcm à {len(str(scale))} chiffres, {dt:.2f} s, p={r.p}")
