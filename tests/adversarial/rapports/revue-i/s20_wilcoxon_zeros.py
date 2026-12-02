"""S20 : Wilcoxon, 16 différences non nulles + 12 zéros gardés en place : la loi
reste-t-elle énumérée sur 2^16 (exacte, rapide) ? p contre l'oracle de s6."""
import time
from fractions import Fraction as F
from cinoc.evaluation.rank_tests import wilcoxon_test
import itertools
def oracle(d):
    nz = [x for x in d if x]; s = sorted(abs(x) for x in nz)
    r = [F(s.index(abs(x)) + len(s) - s[::-1].index(abs(x)) + 1, 2) for x in nz]
    mu = sum(r) / 2; t = sum(ri for ri, x in zip(r, nz) if x > 0)
    c = sum(1 for sg in itertools.product((0, 1), repeat=len(nz)) if abs(sum(ri for ri, b in zip(r, sg) if b) - mu) >= abs(t - mu))
    return F(c, 2 ** len(nz))
d = [F(k % 7 - 2, 3) or F(1, 5) for k in range(16)] + [F(0)] * 12
d = d[::2] + d[1::2]
t = time.perf_counter(); r = wilcoxon_test(d, seed=0, draws=9999); dt = time.perf_counter() - t
print(r, f"{dt:.2f} s ; oracle p = {float(oracle(d))}")
