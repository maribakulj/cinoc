"""reading_order_tau contre (1) un oracle par plus bas ancetre commun sur des ordres
partiels imbriques aleatoires, (2) scipy.stats.kendalltau sur un ordre total.
Regions disjointes (bandes), hypothese = memes boites, ordre plat permute."""
import random
from scipy.stats import kendalltau
from cinoc.domain.layout import LayoutPage, CanonicalLayout, OrderGroup
from tests.adversarial.correspondance._correspondance import region, observer

def tree(rng, ids):
    """Arbre aleatoire d'OrderGroup sur ids ; renvoie (element, chemins) ou chemin
    = liste de (groupe_ordonne?, index de branche)."""
    if len(ids) == 1 or rng.random() < 0.3:
        if len(ids) == 1: return ids[0]
    k = rng.randint(2, min(4, len(ids)))
    cuts = sorted(rng.sample(range(1, len(ids)), k - 1))
    parts = [ids[i:j] for i, j in zip([0] + cuts, cuts + [len(ids)])]
    return OrderGroup(ordered=rng.random() < 0.5, members=tuple(tree(rng, p) for p in parts))

def paths(el, prefix, out):
    if isinstance(el, str): out[el] = prefix; return
    for k, m in enumerate(el.members): paths(m, prefix + [(id(el), el.ordered, k)], out)

def oracle(root_members, hyp_rank):
    out = {}
    for k, m in enumerate(root_members): paths(m, [(0, True, k)], out)
    ids = list(out); disc = tot = 0
    for a in ids:
        for b in ids:
            if a == b: continue
            pa, pb = out[a], out[b]; d = 0
            while pa[d][0] == pb[d][0] and pa[d][2] == pb[d][2]: d += 1
            assert pa[d][0] == pb[d][0]
            if pa[d][1] and pa[d][2] < pb[d][2]:
                tot += 1; disc += hyp_rank[a] > hyp_rank[b]
    return disc, tot

rng = random.Random(3); bad = 0
for t in range(1500):
    n = rng.randint(2, 9); ids = [f"r{k}" for k in range(n)]
    boxes = {i: (0, 10 * k, 100, 10 * k + 8) for k, i in enumerate(rng.sample(ids, n))}
    regs = [region(i, boxes[i], i) for i in ids]
    root = tree(rng, ids)
    members = root.members if isinstance(root, OrderGroup) and root.ordered else (root,)
    if isinstance(root, str): members = (root,)
    ref = CanonicalLayout(pages=(LayoutPage(width=100, height=200, regions=tuple(regs), reading_order=tuple(members)),))
    perm = ids[:]; rng.shuffle(perm)
    hyp = CanonicalLayout(pages=(LayoutPage(width=100, height=200, regions=tuple(region(i, boxes[i], i) for i in perm), reading_order=tuple(perm)),))
    o = observer("reading_order_tau", ref, hyp)
    exp = oracle(members, {i: k for k, i in enumerate(perm)})
    if (o.stat.count, o.stat.total) != exp:
        bad += 1
        if bad < 4: print("MISMATCH", members, perm, (o.stat.count, o.stat.total), exp)
# scipy sur ordre total
for t in range(300):
    n = rng.randint(2, 12); ids = [f"r{k}" for k in range(n)]
    regs = [region(i, (0, 10 * k, 100, 10 * k + 8), i) for k, i in enumerate(ids)]
    perm = ids[:]; rng.shuffle(perm)
    ref = CanonicalLayout(pages=(LayoutPage(width=100, height=200, regions=tuple(regs), reading_order=tuple(ids)),))
    hyp = CanonicalLayout(pages=(LayoutPage(width=100, height=200, regions=tuple(regs), reading_order=tuple(perm)),))
    o = observer("reading_order_tau", ref, hyp)
    tau = kendalltau(range(n), [perm.index(i) for i in ids]).statistic
    if abs(o.stat.count / o.stat.total - (1 - tau) / 2) > 1e-12: bad += 1; print("SCIPY", ids, perm)
print("mismatches", bad)
