"""(v2, 4e complement : texte absent = "", cle = (y0,x0,y1,x1,texte,rang)) Oracle d'enumeration lexicographique (criteres 1-4 du § 2.4 a), en Fraction,
compare a cinoc.evaluation.matching.match sur des instances adverses."""
import random, sys, itertools
from fractions import Fraction
from cinoc.evaluation.matching import Candidate, match

def lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]

def area(b): return (b[2]-b[0])*(b[3]-b[1])
def inter(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    return w*h if w > 0 and h > 0 else 0

def admissible(r, h):
    if r.box is None or h.box is None or area(r.box) <= 0 or area(h.box) <= 0: return False
    if r.group != h.group: return False
    i = inter(r.box, h.box); u = area(r.box) + area(h.box) - i
    return i > 0 and Fraction(i, u) >= Fraction(1, 2)

def gkey(b): return (b[1], b[0], b[3], b[2])

def criteria(refs, hyps, pairs):
    iou = sum((Fraction(inter(refs[i].box, hyps[j].box), area(refs[i].box)+area(hyps[j].box)-inter(refs[i].box, hyps[j].box)) for i, j in pairs), Fraction(0))
    d = sum(lev(refs[i].text or "", hyps[j].text or "") for i, j in pairs)
    canon = sorted((gkey(refs[i].box) + (refs[i].text or "", refs[i].rank), gkey(hyps[j].box) + (hyps[j].text or "", hyps[j].rank)) for i, j in pairs)
    return (len(pairs), iou, -d), canon

def better(a, b):
    """a strictly better than b."""
    if a[0] != b[0]: return a[0] > b[0]
    return a[1] < b[1]

def oracle(refs, hyps, fixed=()):
    fr = {i for i, _ in fixed}; fh = {j for _, j in fixed}
    edges = [(i, j) for i in range(len(refs)) for j in range(len(hyps)) if i not in fr and j not in fh and admissible(refs[i], hyps[j])]
    best = None
    def rec(k, used_r, used_h, chosen):
        nonlocal best
        if k == len(edges):
            c = criteria(refs, hyps, chosen)
            if best is None or better(c, best[0]): best = (c, list(chosen))
            return
        rec(k + 1, used_r, used_h, chosen)
        i, j = edges[k]
        if i not in used_r and j not in used_h:
            chosen.append((i, j)); rec(k + 1, used_r | {i}, used_h | {j}, chosen); chosen.pop()
    rec(0, frozenset(), frozenset(), [])
    return best

def rand_inst(rng, n, m):
    templates = [(0,0,10,10),(0,0,10,12),(1,0,11,10),(0,0,20,10),(5,0,15,10),(0,0,14,10),(0,0,10,20),(2,2,12,12),(0,0,0,10),(3,3,3,3)]
    def box():
        r = rng.random()
        if r < 0.08: return None
        if r < 0.6: return rng.choice(templates)
        x, y = rng.randint(0, 6), rng.randint(0, 6)
        return (x, y, x + rng.randint(0, 12), y + rng.randint(0, 12))
    def text():
        r = rng.random()
        if r < 0.15: return None
        return "".join(rng.choice("ab") for _ in range(rng.randint(0, 3)))
    refs = [Candidate(box(), text(), rng.choice([None, None, "X"]), rank=k) for k in range(n)]
    hyps = [Candidate(box(), text(), rng.choice([None, None, "X"]), rank=k) for k in range(m)]
    return refs, hyps

def main(seed=0, trials=4000):
    rng = random.Random(seed)
    bad = 0
    for t in range(trials):
        n, m = rng.randint(0, 5), rng.randint(0, 5)
        refs, hyps = rand_inst(rng, n, m)
        got = match(refs, hyps)
        # bijection & admissibility
        assert len({i for i, _ in got}) == len(got) and len({j for _, j in got}) == len(got)
        assert all(admissible(refs[i], hyps[j]) for i, j in got), (refs, hyps, got)
        exp = oracle(refs, hyps)
        cg = criteria(refs, hyps, got)
        if cg[0] != exp[0][0] or cg[1] != exp[0][1]:
            bad += 1
            if bad <= 3:
                print("MISMATCH", t, refs, hyps, "got", got, cg, "exp", exp)
        # permutation invariance of criteria vector
        p = list(range(m)); rng.shuffle(p)
        hyps2 = [hyps[k] for k in p]
        got2 = match(refs, hyps2)
        c2 = criteria(refs, hyps2, got2)
        if c2 != cg:
            bad += 1; print("PERM", t)
    print("trials", trials, "mismatches", bad)

if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 0, int(sys.argv[2]) if len(sys.argv) > 2 else 4000)
