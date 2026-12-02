"""S22b : Wilcoxon tiré, n non nulles grand : mémoire de scipy.permutation_test."""
import resource, sys, time
from fractions import Fraction as F
import numpy as np
from cinoc.evaluation.rank_tests import wilcoxon_test
n = int(sys.argv[1]); B = int(sys.argv[2])
rng = np.random.default_rng(0)
d = [F(int(x) or 1, 7) for x in rng.integers(-5, 6, n)]
t = time.perf_counter(); r = wilcoxon_test(d, seed=0, draws=B)
print(f"n={n} B={B}: {time.perf_counter()-t:.2f} s, RSS max {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.0f} Mo, p={r.p}")
