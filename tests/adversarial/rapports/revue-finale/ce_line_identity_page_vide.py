"""line_identity_cer : sous filiation, une sortie COMPLÈTE (niveau texte « present »)
qui perd toutes ses lignes est non applicable, alors qu'une sortie qui en garde une
et la transcrit mal est notée. Contrat § 2.4 d (quatrième complément) : « Toute
autre sortie LAYOUT ... a un niveau texte : une page vide y perd toutes ses
régions » ; niveau texte déclaré, « jamais lu dans son contenu » (M4, A1)."""
from cinoc.domain.layout import CanonicalLayout, LayoutPage, Line, Region
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.metrics.layout import line_identity_cer, region_cer

def lay(*lines):
    return CanonicalLayout(pages=(LayoutPage(regions=(Region(id="R1", lines=tuple(Line(id=i, text=t) for i, t in lines)),)),))

ref = lay(("L1", "alpha"), ("L2", "beta"))
coquille = lay(("L1", "alphx"), ("L2", "beta"))
vide_lignes = CanonicalLayout(pages=(LayoutPage(regions=(Region(id="R1", lines=()),)),))
vide_page = CanonicalLayout(pages=(LayoutPage(regions=()),))
for nom, hyp in [("coquille", coquille), ("région sans lignes", vide_lignes), ("page vide", vide_page)]:
    ctx = DocContext(document_id="d", reference=ref, hypothesis=hyp, inherited=True, layout_text_level="present")
    o = line_identity_cer.fn(ctx)
    print(f"{nom:20s} line_identity_cer -> {None if o is None else (o.stat, o.value)}")
