"""Critere 4 : avec deux boites identiques d'un meme cote, le produit departage
par l'indice de declaration, et choisit un appariement geometriquement different
(et pire au critere 4) selon l'ordre de declaration. Recherche d'un exemple minimal."""
import itertools, random, sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from oracle_match import oracle, criteria
from cinoc.evaluation.matching import Candidate, match

base = [(0,0,10,10),(0,0,10,11),(0,0,11,10),(0,1,10,11),(1,0,11,10)]
rng = random.Random(1)
best = None
for t in range(3000):
    n, m = rng.randint(2, 5), rng.randint(2, 5)
    refs = [Candidate(rng.choice(base)) for _ in range(n)]
    hyps = [Candidate(rng.choice(base)) for _ in range(m)]
    exp = oracle(refs, hyps)[0]
    for p in itertools.permutations(range(m)):
        h2 = [hyps[k] for k in p]
        g = criteria(refs, h2, match(refs, h2))
        if g != exp:
            if best is None or n + m < best[0]:
                best = (n + m, refs, h2, match(refs, h2), g, exp)
            break
if best:
    _, refs, hyps, got, g, exp = best
    print("refs", [r.box for r in refs]); print("hyps", [h.box for h in hyps])
    print("produit", got, g[1]); print("oracle ", exp[1])
    # meme instance, hyps permutees
    for p in itertools.permutations(range(len(hyps))):
        h2 = [hyps[k] for k in p]
        print(" perm", p, [h.box for h in h2], "->", sorted((refs[i].box, h2[j].box) for i, j in match(refs, h2)))
