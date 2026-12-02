"""(v2 : document sans aucune region de VT localisee -> None ; page sans VT localisee ecartee) P18 : region_ref_overlap / merge / split contre un oracle en Fraction (coordonnees
relatives a la page), pages de dimensions differentes ; tp/fp/fn inchanges quand on
ajoute des regions qui ne font que fusionner/scinder ? (on verifie seulement que
region_detection ne lit pas les relations : meme tp/fp/fn que l'oracle M8)."""
import random
from fractions import Fraction as F
from cinoc.domain.layout import LayoutPage, CanonicalLayout
from tests.adversarial.correspondance._correspondance import region, observer
def rel(b, W, H): return (F(b[0], W), F(b[1], H), F(b[2], W), F(b[3], H))
def area(b): return (b[2]-b[0])*(b[3]-b[1])
def inter(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    return w*h if w > 0 and h > 0 else 0
def oracle(refp, hypp):
    ov = ovn = mer = spl = hn = 0
    tot = sum(len(rb) for rb, _, _ in refp); loc = sum(1 for rb, _, _ in refp for b in rb if b is not None and area(b) > 0)
    if tot and not loc: return None
    for (rb, rW, rH), (hb, hW, hH) in zip(refp, hypp):
        R = [rel(b, rW, rH) for b in rb if b is not None and area(b) > 0]
        if rb and not R: continue
        D = [rel(b, hW, hH) for b in hb if b is not None and area(b) > 0]
        cross = {i for i, a in enumerate(R) if any(k != i and inter(a, b) > 0 for k, b in enumerate(R))}
        ov += len(cross); ovn += len(R)
        Hs = [g for i, g in enumerate(R) if i not in cross]; hn += len(Hs)
        cov = set()
        for d in D:
            u = [i for i, g in enumerate(Hs) if 2 * inter(g, d) >= area(g)]
            if len(u) >= 2: cov |= set(u)
        mer += len(cov)
        spl += sum(1 for g in Hs if sum(1 for d in D if 2 * inter(g, d) >= area(d)) >= 2)
    return {"region_ref_overlap": (ov, ovn), "region_merge_rate": (mer, hn), "region_split_rate": (spl, hn)}
rng = random.Random(4); bad = 0
for t in range(3000):
    refp, hypp, rpages, hpages = [], [], [], []
    for p in range(rng.randint(1, 2)):
        rW, rH = rng.choice([(100, 100), (300, 200), (7, 9)]); hW, hH = rng.choice([(100, 100), (300, 200), (7, 9), (rW, rH)])
        def boxes(W, H, n):
            out = []
            for _ in range(n):
                if rng.random() < 0.15: out.append(None); continue
                x, y = rng.randint(0, W - 1), rng.randint(0, H - 1)
                out.append((x, y, min(W, x + rng.randint(0, W // 2 + 1)), min(H, y + rng.randint(0, H // 2 + 1))))
            return out
        rb, hb = boxes(rW, rH, rng.randint(0, 5)), boxes(hW, hH, rng.randint(0, 5))
        refp.append((rb, rW, rH)); hypp.append((hb, hW, hH))
        rpages.append(LayoutPage(width=rW, height=rH, regions=tuple(region(f"r{k}", b, "t") for k, b in enumerate(rb))))
        hpages.append(LayoutPage(width=hW, height=hH, regions=tuple(region(f"h{k}", b, "t") for k, b in enumerate(hb))))
    ref, hyp = CanonicalLayout(pages=tuple(rpages)), CanonicalLayout(pages=tuple(hpages))
    exp = oracle(refp, hypp)
    for nom in ("region_ref_overlap", "region_merge_rate", "region_split_rate"):
        o = observer(nom, ref, hyp)
        got = None if o is None else (o.stat.count, o.stat.total)
        want = None if exp is None else exp[nom]
        if got != want:
            bad += 1
            if bad < 5: print("MISMATCH", nom, got, want, refp, hypp)
print("mismatches", bad)
