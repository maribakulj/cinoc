"""Aller-retour layout -> PAGE XML -> layout de reading_order a groupes imbriques."""
import random, sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from tau_oracle import tree
from cinoc.domain.layout import LayoutPage, CanonicalLayout, OrderGroup
from cinoc.formats.pagexml import parse_pagexml, write_pagexml
from cinoc.formats.pagexml.layout_map import page_to_layout, layout_to_page
from cinoc.formats.layout_text import layout_text
from tests.adversarial.correspondance._correspondance import region
rng = random.Random(5); bad = 0
for t in range(800):
    n = rng.randint(1, 7); ids = [f"r{k}" for k in range(n)]
    regs = tuple(region(i, (0, 10 * k, 100, 10 * k + 8), "t" + i) for k, i in enumerate(ids))
    root = tree(rng, ids)
    ro = root.members if isinstance(root, OrderGroup) and root.ordered else (root,)
    lay = CanonicalLayout(pages=(LayoutPage(width=100, height=200, regions=regs, reading_order=tuple(ro)),))
    back = page_to_layout(parse_pagexml(write_pagexml(layout_to_page(lay))))
    if back.pages[0].reading_order != lay.pages[0].reading_order or layout_text(back) != layout_text(lay):
        bad += 1
        if bad < 4: print("DIFF", lay.pages[0].reading_order, "->", back.pages[0].reading_order)
print("mismatches", bad)
