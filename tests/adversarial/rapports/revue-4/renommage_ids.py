"""Invariance par RENOMMAGE des ids (bijection, reading_order renomme de meme),
d'un cote puis de l'autre, sans filiation, sur toutes les metriques de structure.
Reutilise le generateur de perm_toutes_metriques.py (doublons, groupes, regions non
nommees, non localisees, blocs composes)."""
import random, sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
import perm_toutes_metriques as P
from cinoc.domain.layout import OrderGroup, Region
def ren(regs, ro, f):
    def r(x):
        return x.model_copy(update={"id": f[x.id], "regions": tuple(r(c) for c in x.regions)})
    def o(e):
        return f[e] if isinstance(e, str) else OrderGroup(ordered=e.ordered, members=tuple(o(m) for m in e.members))
    return [r(x) for x in regs], tuple(o(e) for e in ro)
def ids(regs):
    out = []
    for x in regs:
        out.append(x.id); out += ids(x.regions)
    return out
rng = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 0); bad = 0
NOMS = [n for n in P.NOMS if not n.startswith("line_identity")]
for t in range(int(sys.argv[2]) if len(sys.argv) > 2 else 1500):
    rr, rro = P.side(rng, "r"); hr, hro = P.side(rng, "h")
    base = P.values(P.mk(rr, rro), P.mk(hr, hro), False)
    for side in ("ref", "hyp"):
        regs, ro = (rr, rro) if side == "ref" else (hr, hro)
        old = ids(regs); new = [f"z{rng.randrange(10**6)}_{k}" for k in range(len(old))]
        f = dict(zip(old, new))
        r2, ro2 = ren(regs, ro, f)
        v = P.values(P.mk(r2, ro2), P.mk(hr, hro), False) if side == "ref" else P.values(P.mk(rr, rro), P.mk(r2, ro2), False)
        if v != base:
            bad += 1
            if bad <= 3:
                print("DIFF", side, [(n, a, b) for n, a, b in zip(P.NOMS, base, v) if a != b])
                print("  ref", [(x.id, x.geometry and x.geometry.bbox, [l.text for l in x.lines], [c.id for c in x.regions]) for x in rr], rro)
                print("  hyp", [(x.id, x.geometry and x.geometry.bbox, [l.text for l in x.lines], [c.id for c in x.regions]) for x in hr], hro)
            break
print("violations", bad)
