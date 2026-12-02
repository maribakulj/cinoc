"""Un bloc compose qui porte des lignes a son niveau (PAGE : TextRegion avec
TextLine ET sous-regions) : la projection lit ce texte (region_units), mais
region_cer apparie les feuilles seules -> ce texte n'est ni compte ni perdu.
M4 : perdre ce texte devrait couter ; ici il coute 0."""
from cinoc.domain.layout import LayoutPage, CanonicalLayout, Region, Line, Geometry, BBox
from cinoc.formats.layout_text import layout_text
from tests.adversarial.correspondance._correspondance import region, observer
g = Geometry(bbox=BBox(x=0, y=0, width=100, height=100))
leaf = region("l", (0, 50, 100, 90), "enfant")
vt = CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=(Region(id="c", geometry=g, lines=(Line(id="c1", text="TITRE DU BLOC"),), regions=(leaf,)),)),))
hyp = CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=(Region(id="c", geometry=g, lines=(), regions=(leaf,)),)),))
print("projection VT :", repr(layout_text(vt)), "| hyp :", repr(layout_text(hyp)))
print("region_cer (texte du bloc perdu) :", observer("region_cer", vt, hyp).stat)
