"""§ 2.4 d (3e complement) : « Une paire heritee exige une geometrie non nulle ».
Region de VT d'aire nulle (largeur 0), meme id et meme geometrie dans l'hypothese,
sous filiation : la paire heritee se forme (texte apparie)."""
from cinoc.domain.layout import LayoutPage, CanonicalLayout
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.regions import match_pages
from tests.adversarial.correspondance._correspondance import region, metrique
vt = CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=(region("a", (10, 0, 10, 50), "abc"), region("b", (50, 50, 90, 90), "x"))),))
hyp = CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=(region("a", (10, 0, 10, 50), "abd"), region("b", (50, 50, 90, 90), "x"))),))
for inh in (False, True):
    pm = match_pages(vt, hyp, inherited=inh)[0]
    o = metrique("region_cer").fn(DocContext(document_id="d", reference=vt, hypothesis=hyp, inherited=inh))
    print("inherited" if inh else "sans filiation", "paires", pm.pairs, "region_cer", o.stat)
