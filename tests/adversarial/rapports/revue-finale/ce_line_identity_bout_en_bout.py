"""Bout en bout (run réel : alto_source → brique filiale déclarée preserves_region_ids) :
une brique qui rend une mise en page COMPLÈTE (outcome ok, niveau texte present)
dont toutes les régions ont perdu leurs lignes. Attendu (§ 2.4 d, M4, A1) : la page
perd toutes ses lignes (errors = reference_length), et la couverture le dit.
Observé : le document sort des attendus de line_identity_cer."""
import sys, tempfile
from pathlib import Path
from tests.adversarial.correspondance._correspondance import (
    brique_layout, transformation, monter, chaine_filiale, T)
from tests.adversarial.correspondance.test_ce_tranche_4_filiation import VT

def sans_lignes(layout):
    pages = []
    for p in layout.pages:
        regions = tuple(r.model_copy(update={"lines": ()}) for r in p.regions)
        pages.append(p.model_copy(update={"regions": regions}))
    return layout.model_copy(update={"pages": tuple(pages)})

def une_lettre(layout):
    pages = []
    for p in layout.pages:
        regs = []
        for r in p.regions:
            lines = tuple(l.model_copy(update={"text": l.text[:-1] + "x"}) for l in r.lines)
            regs.append(r.model_copy(update={"lines": lines}))
        pages.append(p.model_copy(update={"regions": tuple(regs)}))
    return layout.model_copy(update={"pages": tuple(pages)})

for nom, f in [("coquilles", une_lettre), ("lignes perdues", sans_lignes)]:
    tmp = Path(tempfile.mkdtemp())
    b = brique_layout("ce_" + nom.replace(" ", "_"), transformation(f), entree=T.LAYOUT, declare=True)
    c = monter(tmp, verite=VT, pipeline_=chaine_filiale(b), briques=[b], metriques=("line_identity_cer", "region_cer"))
    for m in ("line_identity_cer", "region_cer"):
        s = c.score(m)
        print(f"{nom:15s} {m:18s} applicability={s.applicability} availability={s.availability} validity={s.validity} stat={s.stat}")
    for p in c.resultat.pipelines:
        for a in p.conditional_aggregate:
            print(f"   agrégat {a.metric}: value={a.value} support={a.support} expected={a.expected} coverage={a.coverage}")
