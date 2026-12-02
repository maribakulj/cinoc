"""Une seconde projection layout -> texte survit : app.dataset_standardize._page_text
(ordre du XML) ecrit la VT texte <id>.gt.txt d'un dataset standardise, quand
formats.layout_text suit le ReadingOrder. § 2.4 : « formats.layout_text est l'unique
projection » ; M7 : un layout identique donne un CER nul sous toute vue."""
from cinoc.formats.pagexml import parse_pagexml
from cinoc.formats.pagexml.layout_map import page_to_layout
from cinoc.formats.layout_text import layout_text
from cinoc.app.dataset_standardize import _page_text
from cinoc.evaluation.metrics.text import _edit_distance
NS = "http://schema.primaresearch.org/PAGE/gts/pagecontent/2019-07-15"
def reg(i, y, t):
    return (f'<TextRegion id="{i}"><Coords points="0,{y} 100,{y} 100,{y+10} 0,{y+10}"/>'
            f'<TextLine id="{i}l"><Coords points="0,{y} 100,{y} 100,{y+10} 0,{y+10}"/>'
            f'<TextEquiv><Unicode>{t}</Unicode></TextEquiv></TextLine></TextRegion>')
xml = (f'<PcGts xmlns="{NS}"><Page imageFilename="p.jpg" imageWidth="100" imageHeight="100">'
       '<ReadingOrder><OrderedGroup id="ro"><RegionRefIndexed index="0" regionRef="b"/>'
       '<RegionRefIndexed index="1" regionRef="a"/></OrderedGroup></ReadingOrder>'
       + reg("a", 0, "premier dans le XML") + reg("b", 50, "premier dans l'ordre") + '</Page></PcGts>').encode()
doc = parse_pagexml(xml)
gt = _page_text(doc.pages[0]); hyp = layout_text(page_to_layout(doc))
print("gt.txt (dataset_standardize) :", repr(gt))
print("layout_text (meme PAGE)      :", repr(hyp))
print("CER d'un candidat LAYOUT identique a la VT :", _edit_distance(gt, hyp), "/", len(gt))
