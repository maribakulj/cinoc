"""Cout de match() : (a) n regions disjointes (cas courant), (b) une composante
dense : n boites presque confondues de chaque cote (segmenteur qui duplique)."""
import random, sys, time
from cinoc.evaluation.matching import Candidate, match
rng = random.Random(0)
mode, n = sys.argv[1], int(sys.argv[2])
if mode == "disjoint":
    refs = [Candidate((0, 30*k, 1000, 30*k+25), "x"*rng.randint(10, 60)) for k in range(n)]
    hyps = [Candidate((rng.randint(0, 3), 30*k+rng.randint(0, 3), 1000, 30*k+25), "x"*rng.randint(10, 60)) for k in range(n)]
else:
    refs = [Candidate((rng.randint(0, 5), rng.randint(0, 5), 1000+rng.randint(0, 5), 1000+rng.randint(0, 5)), "ab"*rng.randint(1, 30)) for k in range(n)]
    hyps = [Candidate((rng.randint(0, 5), rng.randint(0, 5), 1000+rng.randint(0, 5), 1000+rng.randint(0, 5)), "ab"*rng.randint(1, 30)) for k in range(n)]
t = time.perf_counter(); p = match(refs, hyps); dt = time.perf_counter() - t
print(mode, n, "paires", len(p), "s", round(dt, 2))
