"""S22 : coût des rangs avec beaucoup d'ex æquo / zéros (temps, RSS)."""
import resource, time
from fractions import Fraction as F
import numpy as np
from cinoc.evaluation.rank_tests import friedman_test, wilcoxon_test
rng = np.random.default_rng(0)
def mesure(label, fn):
    t = time.perf_counter(); r = fn(); dt = time.perf_counter() - t
    print(f"{label:58s} {dt:6.2f} s  RSS max {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:6.0f} Mo  p={r.p} n_draws={r.n_draws}", flush=True)
d = [F(0)] * 3000
for i in rng.choice(3000, 16, replace=False): d[i] = F(int(rng.integers(-3, 4)) or 1, 7)
mesure("Wilcoxon 3000 diff., 16 non nulles (énuméré)", lambda: wilcoxon_test(d, seed=0, draws=9999))
d2 = [F(0)] * 3000
for i in rng.choice(3000, 400, replace=False): d2[i] = F(int(rng.integers(-2, 3)) or 1, 5)
mesure("Wilcoxon 3000 diff., 400 non nulles à 4 valeurs (tiré)", lambda: wilcoxon_test(d2, seed=0, draws=14399))
rows = [[F(int(x), 4) for x in rng.integers(0, 2, 6)] for _ in range(3000)]
mesure("Friedman k=6, 3000 blocs, valeurs 0/1 (ex æquo massifs)", lambda: friedman_test(rows, seed=0, draws=14399))
rows2 = [[F(1)] * 6 for _ in range(2999)] + [[F(0), F(1), F(1), F(1), F(1), F(2)]]
mesure("Friedman k=6, 2999 blocs constants + 1", lambda: friedman_test(rows2, seed=0, draws=9999))
rows3 = [[F(int(x)) for x in rng.integers(0, 2, 8)] for _ in range(2)]
mesure("Friedman k=8, 2 blocs ((8!)^2 > 2^16 : tiré)", lambda: friedman_test(rows3, seed=0, draws=9999))
rows4 = [[F(int(x)) for x in rng.integers(0, 3, 4)] for _ in range(3)]
mesure("Friedman k=4, 3 blocs (énuméré, 13 824)", lambda: friedman_test(rows4, seed=0, draws=9999))
