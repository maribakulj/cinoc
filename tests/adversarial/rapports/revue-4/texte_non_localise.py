"""4e complement : « produire du texte non localise n'est jamais pire que ne rien
produire » et M4 (perdre une region n'est jamais mieux note qu'une coquille).
VT : une region localisee 'abc'. Hypotheses : (A) coquille ; (B) page vide ;
(C) la meme region SANS geometrie (texte non localise) ; (D) region localisee sans
ligne (segmentation seule) ; (E) C + D."""
from cinoc.domain.layout import LayoutPage, CanonicalLayout
from cinoc.evaluation.context import DocContext
from tests.adversarial.correspondance._correspondance import region, metrique
m = metrique("region_cer")
vt = CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=(region("r", (0, 0, 50, 50), "abc"),)),))
H = {"A coquille": [region("h", (0, 0, 50, 50), "abd")], "B rien": [],
     "C texte non localise": [region("h", None, "abc")], "D region sans ligne": [region("h", (0, 0, 50, 50), None)],
     "E C + D": [region("h", None, "abc"), region("g", (0, 0, 50, 50), None)]}
for k, regs in H.items():
    for partial in (False, True):
        o = m.fn(DocContext(document_id="d", reference=vt, hypothesis=CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=tuple(regs)),)), partial=partial))
        print(f"{k:22s} partial={partial!s:5s} region_cer = {None if o is None else (o.stat.errors, o.stat.reference_length)}")
