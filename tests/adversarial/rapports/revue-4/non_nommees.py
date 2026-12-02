"""§ 2.4 d, 3e complement : « les regions que l'ordre ne nomme pas viennent apres
celles qu'il nomme, dans l'ordre canonique N7 » ; N7 : « jamais dans l'ordre de
declaration ». Le produit les range dans l'ordre declare, et la reference les
ORDONNE entre elles (paires du tau)."""
from cinoc.domain.layout import LayoutPage, CanonicalLayout
from cinoc.formats.layout_text import layout_text, ordered_pairs, reading_sequence
from tests.adversarial.correspondance._correspondance import region, observer
a = region("a", (0, 0, 100, 5), "A"); b = region("b", (0, 10, 100, 15), "B"); c = region("c", (0, 50, 100, 55), "C")
for regs in ((a, c, b), (a, b, c)):
    p = LayoutPage(width=100, height=100, regions=regs, reading_order=("a",))
    seq, _ = reading_sequence(p)
    print("declare", [r.id for r in regs], "-> projection", repr(layout_text(CanonicalLayout(pages=(p,)))),
          "paires ordonnees", sorted((seq[i].id, seq[j].id) for i, j in ordered_pairs(p, seq)))
ref = CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=(a, c, b), reading_order=("a",)),))
hyp = CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=(a, b, c), reading_order=("a", "b", "c")),))
o = observer("reading_order_tau", ref, hyp)
print("tau ref(a ; c,b non nommees) vs hyp(a,b,c) : discordantes/paires =", o.stat.count, "/", o.stat.total,
      "(attendu 0 discordante : l'ordre canonique de c,b est b,c)")
