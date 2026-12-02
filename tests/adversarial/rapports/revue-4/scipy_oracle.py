"""Oracle linear_sum_assignment (criteres 1 et 2) sur composantes denses n=60..120."""
import random, sys
from fractions import Fraction
import numpy as np
from scipy.optimize import linear_sum_assignment
from cinoc.evaluation.matching import Candidate, match, intersection
def area(b): return (b[2]-b[0])*(b[3]-b[1])
rng = random.Random(int(sys.argv[1])); n = int(sys.argv[2]); bad = 0
for t in range(int(sys.argv[3])):
    mk = lambda: (lambda x, y: (x, y, x + rng.randint(80, 120), y + rng.randint(80, 120)))(rng.randint(0, 60), rng.randint(0, 60))
    refs = [Candidate(mk()) for _ in range(n)]; hyps = [Candidate(mk()) for _ in range(rng.randint(n//2, n))]
    W = np.zeros((len(refs), len(hyps)))
    for i, r in enumerate(refs):
        for j, h in enumerate(hyps):
            it = intersection(r.box, h.box); u = area(r.box)+area(h.box)-it
            if it > 0 and 2*it >= u: W[i, j] = 1e6 + it/u
    ri, ci = linear_sum_assignment(W, maximize=True)
    sp = [(i, j) for i, j in zip(ri, ci) if W[i, j] > 0]
    got = match(refs, hyps)
    def s(p): return len(p), sum(Fraction(intersection(refs[i].box, hyps[j].box), area(refs[i].box)+area(hyps[j].box)-intersection(refs[i].box, hyps[j].box)) for i, j in p)
    a, b = s(got), s(sp)
    if a[0] != b[0] or a[1] < b[1] - Fraction(1, 10**6):
        bad += 1; print("MISMATCH", a[0], float(a[1]), b[0], float(b[1]))
print("n", n, "mismatches", bad)
