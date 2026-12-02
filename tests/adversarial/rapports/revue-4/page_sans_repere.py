"""§ 2.4 d (3e complement) : « la regle fn vaut pour les regions isolees d'une page
qui en a de geolocalisables » ; « une page sans dimensions entieres n'a pas de
repere ». Document a deux pages : p1 geolocalisee, p2 sans dimensions. Hypothese
identique a la VT. Le produit compte les regions de p2 en fn (et leur texte perdu
+ insere), et la paire heritee sur p2 se forme quand meme sous filiation."""
from cinoc.domain.layout import LayoutPage, CanonicalLayout
from cinoc.evaluation.context import DocContext
from tests.adversarial.correspondance._correspondance import region, metrique
p1 = LayoutPage(width=100, height=100, regions=(region("a", (0, 0, 50, 50), "aa"),))
p2 = LayoutPage(width=None, height=None, regions=(region("b", (0, 0, 50, 50), "bb"),))
vt = CanonicalLayout(pages=(p1, p2))
for inh in (False, True):
    for nom in ("region_detection", "region_cer"):
        o = metrique(nom).fn(DocContext(document_id="d", reference=vt, hypothesis=vt, inherited=inh))
        print("inherited" if inh else "sans filiation", nom, None if o is None else o.stat)
