"""S19 : coût du SF macro exact (chemin entiers Python) sur de grands corpus :
CER par page k/n, n ∈ [800, 1300] ; B = draws_for(1) = 9 999."""
import math, sys, time
from fractions import Fraction as F
import numpy as np
from cinoc.evaluation.sign_flip import sign_flip
rng = np.random.default_rng(1)
for units in map(int, sys.argv[1:]):
    n = rng.integers(800, 1300, units)
    e = [F(int(rng.binomial(x, .3)), int(x)) - F(int(rng.binomial(x, .27)), int(x)) for x in n]
    scale = math.lcm(*(x.denominator for x in e))
    t = time.perf_counter(); r = sign_flip(e, [F(1)] * units, seed=0); dt = time.perf_counter() - t
    print(f"{units} unités : lcm à {len(str(scale))} chiffres ; {dt:.1f} s ; p = {r.p}", flush=True)
