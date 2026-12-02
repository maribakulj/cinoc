"""4e complement : M8 invariant par permutation pour le resultat de TOUTES les
metriques de structure (tau et coverage compris). On permute les declarations de
regions des deux cotes et les membres des groupes non ordonnes ; boites et textes
souvent egaux (doublons), regions non nommees, groupes, regions non localisees,
blocs composes a texte propre."""
import random, sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from cinoc.domain.layout import LayoutPage, CanonicalLayout, OrderGroup, Region, Line, Geometry, BBox
from cinoc.evaluation.context import DocContext
from tests.adversarial.correspondance._correspondance import region, metrique
NOMS = ["region_cer", "region_detection", "region_ref_overlap", "region_merge_rate", "region_split_rate",
        "reading_order_tau", "reading_order_coverage", "line_identity_cer", "line_identity_coverage"]
M = {n: metrique(n) for n in NOMS}
def shuffle(el, rng):
    if isinstance(el, str): return el
    ms = [shuffle(m, rng) for m in el.members]
    if not el.ordered: rng.shuffle(ms)
    return OrderGroup(ordered=el.ordered, members=tuple(ms))
def side(rng, prefix):
    n = rng.randint(1, 6); regs = []
    boxes = [(0, 0, 10, 10), (0, 0, 10, 11), (1, 0, 11, 10), (0, 20, 10, 30), None, (5, 5, 5, 9)]
    for k in range(n):
        b = rng.choice(boxes); t = rng.choice(["a", "b", "ab", None])
        r = region(f"{prefix}{k}", b, t)
        if rng.random() < 0.15:
            g = None if b is None else Geometry(bbox=BBox(x=b[0], y=b[1], width=b[2]-b[0], height=b[3]-b[1]))
            r = Region(id=f"{prefix}{k}", geometry=g, lines=(Line(id=f"{prefix}{k}.own", text="T"),), regions=(region(f"{prefix}{k}c", (0, 0, 10, 10), "c"),))
        regs.append(r)
    ids = [r.id for r in regs]; rng.shuffle(ids)
    named = ids[: rng.randint(0, len(ids))]
    ro, i = [], 0
    while i < len(named):
        k = rng.randint(1, 3)
        chunk = named[i:i + k]; i += k
        ro.append(chunk[0] if len(chunk) == 1 else OrderGroup(ordered=rng.random() < 0.5, members=tuple(chunk)))
    return regs, tuple(ro)
def mk(regs, ro): return CanonicalLayout(pages=(LayoutPage(width=40, height=40, regions=tuple(regs), reading_order=ro),))
def values(ref, hyp, inh):
    out = []
    for n in NOMS:
        o = M[n].fn(DocContext(document_id="d", reference=ref, hypothesis=hyp, inherited=inh))
        out.append(None if o is None else o.stat)
    return out
rng = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 0); bad = 0
for t in range(int(sys.argv[2]) if len(sys.argv) > 2 else 1500):
    rr, rro = side(rng, "r"); hr, hro = side(rng, "r" if rng.random() < 0.5 else "h")
    inh = rng.random() < 0.3
    base = values(mk(rr, rro), mk(hr, hro), inh)
    for _ in range(3):
        r2 = rr[:]; rng.shuffle(r2); h2 = hr[:]; rng.shuffle(h2)
        v = values(mk(r2, tuple(shuffle(e, rng) for e in rro)), mk(h2, tuple(shuffle(e, rng) for e in hro)), inh)
        if v != base:
            bad += 1
            if bad <= 3:
                diff = [(n, a, b) for n, a, b in zip(NOMS, base, v) if a != b]
                print("DIFF inh=", inh, diff, "\n ref", [(r.id, r.geometry and r.geometry.bbox, [l.text for l in r.lines], bool(r.regions)) for r in rr], rro,
                      "\n hyp", [(r.id, r.geometry and r.geometry.bbox, [l.text for l in r.lines], bool(r.regions)) for r in hr], hro)
            break
print("violations", bad)
