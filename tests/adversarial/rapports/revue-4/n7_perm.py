"""M7/N7 : permuter les declarations des groupes non ordonnes (recursivement) ne
change ni la projection ni order_by_id ; boites a (y0,x0) ex aequo, membres sans
geometrie, groupes imbriques. Permute aussi l'ordre de declaration des regions."""
import random, sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from tau_oracle import tree
from cinoc.domain.layout import LayoutPage, CanonicalLayout, OrderGroup
from cinoc.formats.layout_text import layout_text, layout_order_by_id
from tests.adversarial.correspondance._correspondance import region

def shuffle(el, rng):
    if isinstance(el, str): return el
    ms = [shuffle(m, rng) for m in el.members]
    if not el.ordered: rng.shuffle(ms)
    return OrderGroup(ordered=el.ordered, members=tuple(ms))

rng = random.Random(11); bad = 0
for t in range(3000):
    n = rng.randint(2, 8); ids = [f"r{k}" for k in range(n)]
    def box():
        if rng.random() < 0.2: return None
        y, x = rng.choice([0, 0, 10, 20]), rng.choice([0, 0, 30])
        return (x, y, x + rng.randint(1, 40), y + rng.randint(1, 30))
    regs = [region(i, box(), "t" + i) for i in ids]
    root = tree(rng, ids)
    ro = (root,) if not isinstance(root, OrderGroup) or not root.ordered else root.members
    base = None
    for k in range(4):
        ro2 = tuple(shuffle(e, rng) for e in ro)
        regs2 = regs[:]; rng.shuffle(regs2)
        lay = CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=tuple(regs2), reading_order=ro2),))
        out = (layout_text(lay), layout_order_by_id(lay))
        if base is None: base = out
        elif out != base:
            bad += 1
            if bad < 4: print("DIFF", ro, ro2, base, out)
            break
print("mismatches", bad)
