"""4e complement : « deux regions de meme cle ont le meme rang et sont
interchangeables (aucune metrique ne les distingue) » ; N7 : l'id ne departage que
des membres de meme boite et de meme texte. Contre-exemple : deux blocs composes A
et B d'un groupe non ordonne, de meme union de boites et de meme texte ; A porte sa
ligne propre dans une boite localisee, B dans une boite d'aire nulle. Leurs enfants
Ac et Bc ont la meme cle. L'id (plus petit id du membre) decide lequel est apparie,
et reading_order_tau change au simple renommage des ids de la VT."""
from cinoc.domain.layout import LayoutPage, CanonicalLayout, OrderGroup, Region, Line, Geometry, BBox
from tests.adversarial.correspondance._correspondance import region, observer
g = Geometry(bbox=BBox(x=0, y=0, width=10, height=10))
nulle = Geometry(bbox=BBox(x=5, y=5, width=0, height=4))
def vt(ida, idb):
    A = Region(id=ida, geometry=g, lines=(Line(id=ida + ".l", text="T"),), regions=(region(ida + "c", (0, 0, 10, 10), "c"),))
    B = Region(id=idb, geometry=nulle, lines=(Line(id=idb + ".l", text="T"),), regions=(region(idb + "c", (0, 0, 10, 10), "c"),))
    return CanonicalLayout(pages=(LayoutPage(width=40, height=40, regions=(A, B), reading_order=(OrderGroup(ordered=False, members=(ida, idb)),)),))
hyp = CanonicalLayout(pages=(LayoutPage(width=40, height=40, regions=(region("h1", (0, 0, 10, 10), "c"), region("h2", (0, 0, 10, 10), "T")), reading_order=("h1", "h2")),))
for ida, idb in (("a", "b"), ("b", "a")):
    o = observer("reading_order_tau", vt(ida, idb), hyp)
    c = observer("region_cer", vt(ida, idb), hyp)
    print(f"A={ida!r} B={idb!r} : tau {o.stat.count}/{o.stat.total}  region_cer {c.stat.errors}/{c.stat.reference_length}")
