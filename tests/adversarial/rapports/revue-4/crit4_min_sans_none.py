"""Plus petit exemple ou le produit choisit, a criteres 1-3 egaux, un appariement
strictement pire au critere 4 (liste triee des cles geometriques (y0,x0,y1,x1)
des paires) que l'optimum de l'enumeration."""
import random, sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from oracle_match import oracle, criteria
from cinoc.evaluation.matching import Candidate, match
base = [(0,0,10,10),(0,0,10,11),(0,0,11,10),(0,1,10,11),(1,0,11,10)]
rng = random.Random(5); best = None
for t in range(60000):
    n, m = rng.randint(2, 4), rng.randint(2, 4)
    if best and n + m >= best[0]: continue
    c = lambda: Candidate(rng.choice(base), rng.choice(["a", "b", "ab", ""]))
    refs = [c() for _ in range(n)]; hyps = [c() for _ in range(m)]
    got = match(refs, hyps); g = criteria(refs, hyps, got); e = oracle(refs, hyps)
    if g != e[0]: best = (n + m, refs, hyps, got, g, e)
_, refs, hyps, got, g, e = best
print("refs", [(r.box, r.text) for r in refs]); print("hyps", [(h.box, h.text) for h in hyps])
print("produit", got, g); print("oracle ", e[1], e[0])
