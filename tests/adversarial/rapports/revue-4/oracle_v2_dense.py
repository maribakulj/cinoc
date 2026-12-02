"""Instances denses (beaucoup d'ex aequo), coordonnees enormes, tailles 6-7."""
import random, sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from oracle_v2 import oracle, criteria, admissible
from cinoc.evaluation.matching import Candidate, match

rng = random.Random(int(sys.argv[1]))
K = int(sys.argv[2])  # multiplicateur de coordonnees
bad = 0
for t in range(int(sys.argv[3])):
    n, m = rng.randint(3, 6), rng.randint(3, 6)
    base = [(0,0,10,10),(0,0,10,11),(0,0,11,10),(0,1,10,11),(1,0,11,10)]
    off = rng.randint(0, 3) * 10**40
    def c():
        b = rng.choice(base)
        b = tuple(v * K + off for v in b)
        return Candidate(b, rng.choice(["a", "b", "ab", None]), rank=rng.randint(0, 2))
    refs = [c() for _ in range(n)]; hyps = [c() for _ in range(m)]
    got = match(refs, hyps)
    exp = oracle(refs, hyps)
    cg = criteria(refs, hyps, got)
    if cg[0] != exp[0][0] or cg[1] != exp[0][1]:
        bad += 1
        if bad < 3: print("MISMATCH", refs, hyps, got, cg, exp)
print("dense", K, "mismatches", bad)
