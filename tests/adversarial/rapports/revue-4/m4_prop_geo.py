"""Variante : region modifiee geolocalisee, page geolocalisable. M4 : perdre une region n'est jamais mieux note qu'une coquille (region_cer),
avec/sans filiation, regions sans geometrie, boites qui se recouvrent, imbrication."""
import random
from cinoc.domain.layout import LayoutPage, CanonicalLayout, Region
from cinoc.evaluation.context import DocContext
from tests.adversarial.correspondance._correspondance import region, metrique
m = metrique("region_cer")
def cer(ref, hyp, inh):
    o = m.fn(DocContext(document_id="d", reference=ref, hypothesis=hyp, inherited=inh, partial=True))
    return None if o is None else (o.stat.errors, o.stat.reference_length)
rng = random.Random(2); bad = 0; n_ok = 0
for t in range(4000):
    n = rng.randint(1, 5)
    def box():
        if rng.random() < 0.2: return None
        x, y = rng.randint(0, 20), rng.randint(0, 20)
        return (x, y, x + rng.randint(5, 30), y + rng.randint(5, 30))
    regs = [region(f"r{k}", box(), "".join(rng.choice("abc") for _ in range(rng.randint(1, 4)))) for k in range(n)]
    nested = rng.random() < 0.3 and n >= 2
    def page(rs):
        rs = list(rs)
        if nested and len(rs) >= 2:
            rs = [Region(id="blk", geometry=None, regions=tuple(rs[:2]))] + rs[2:]
        return CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=tuple(rs)),))
    ref = page(regs)
    k = rng.randrange(n)
    t0 = regs[k].lines[0].text
    typo = regs[:]; typo[k] = region(regs[k].id, None if regs[k].geometry is None else (regs[k].geometry.bbox.x, regs[k].geometry.bbox.y, regs[k].geometry.bbox.x + regs[k].geometry.bbox.width, regs[k].geometry.bbox.y + regs[k].geometry.bbox.height), ("z" + t0[1:]))
    lost = regs[:k] + regs[k + 1:]
    if regs[k].geometry is None or all(r.geometry is None for r in regs): continue
    for inh in (False, True):
        a, b = cer(ref, page(typo), inh), cer(ref, page(lost) if lost else CanonicalLayout(pages=(LayoutPage(width=100, height=100),)), inh)
        if a is None or b is None: continue
        n_ok += 1
        if b[0] < a[0]:
            bad += 1
            if bad < 4: print("M4", inh, [(r.id, r.geometry and r.geometry.bbox, r.lines[0].text) for r in regs], "k", k, a, b)
print("cas", n_ok, "violations", bad)
