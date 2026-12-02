"""S20b : Wilcoxon énuméré avec zéros gardés en place : la loi de scipy est-elle
énumérée sur 2^(n total) au lieu de 2^(n non nulles) ? Temps et mémoire selon le
nombre de zéros (10 non nulles fixes), p contre l'oracle."""
import resource, sys, time
from fractions import Fraction as F
from cinoc.evaluation.rank_tests import wilcoxon_test
from s20_oracle import oracle
nz = [F(k % 7 - 2, 3) or F(1, 5) for k in range(10)]
for zeros in map(int, sys.argv[1:]):
    d = nz + [F(0)] * zeros
    t = time.perf_counter(); r = wilcoxon_test(d, seed=0, draws=9999); dt = time.perf_counter() - t
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(f"10 non nulles + {zeros:2d} zéros : p = {r.p} (oracle {float(oracle(d))}), n_draws = {r.n_draws}, {dt:.2f} s, RSS max {rss:.0f} Mo", flush=True)
