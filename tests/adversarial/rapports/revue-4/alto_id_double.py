"""Un ALTO dont deux TextBlock portent le meme ID : le mapping construit un
reading_order explicite avec l'id deux fois -> refus du domaine -> sortie illisible,
pour TOUTES les vues (y compris le CER texte projete), notee comme une sortie vide.
Et un PAGE sans ReadingOrder : l'ordre de la VT est l'ordre de declaration XML."""
from cinoc.formats.alto import parse_alto
from cinoc.formats.alto.layout_map import alto_to_layout
from cinoc.formats.pagexml import parse_pagexml
from cinoc.formats.pagexml.layout_map import page_to_layout
from cinoc.formats.layout_text import layout_text
from tests.adversarial.correspondance._correspondance import alto
x = alto([("b1", (0, 0, 100, 40), "premier"), ("b1", (0, 50, 100, 90), "second")])
try:
    print("ALTO a ID double ->", repr(layout_text(alto_to_layout(parse_alto(x)))))
except Exception as e:
    print("ALTO a ID double -> refuse :", type(e).__name__, str(e).splitlines()[0][:120])
NS = "http://schema.primaresearch.org/PAGE/gts/pagecontent/2019-07-15"
def reg(i, y, t):
    return (f'<TextRegion id="{i}"><Coords points="0,{y} 100,{y} 100,{y+10} 0,{y+10}"/>'
            f'<TextLine id="{i}l"><Coords points="0,{y} 100,{y} 100,{y+10} 0,{y+10}"/>'
            f'<TextEquiv><Unicode>{t}</Unicode></TextEquiv></TextLine></TextRegion>')
for body in (reg("b", 50, "BAS") + reg("a", 0, "HAUT"), reg("a", 0, "HAUT") + reg("b", 50, "BAS")):
    lay = page_to_layout(parse_pagexml(f'<PcGts xmlns="{NS}"><Page imageFilename="p.jpg" imageWidth="100" imageHeight="100">{body}</Page></PcGts>'.encode()))
    print("PAGE sans ReadingOrder : reading_order", lay.pages[0].reading_order, "-> projection", repr(layout_text(lay)))
