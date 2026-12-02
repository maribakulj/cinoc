"""Condition 1 (§ 2.4 d) satisfaite sans que la chaine ait lu la VT : alto_source
declare dans unit_inputs **chaque emplacement tente** (<stem>.xml puis
<stem>.alto.xml). Si l'OCR est d1.xml (lu) et la VT d1.alto.xml (non lue), les
octets de la VT figurent dans reads -> filiation fausse.
Attendu (contrat, comme test_m8_filiation__d_autres_octets_que_ceux_de_la_vt_ne_prouvent_rien) :
region_cer 21/25 et region_detection (2, 0, 0)."""
import tempfile
from pathlib import Path
from tests.adversarial.correspondance._correspondance import (
    brique_layout, chaine_filiale, monter, transformation)
from tests.adversarial.correspondance.test_ce_tranche_4_filiation import VT, _remplace_r2_par_h2
from tests.adversarial.applicabilite_echecs._kit import T

for nom_vt in ("d1.gt.xml", "d1.alto.xml"):
    with tempfile.TemporaryDirectory() as d:
        brique = brique_layout("ce_voisin", transformation(_remplace_r2_par_h2), entree=T.LAYOUT, declare=True)
        ocr = VT.replace(b"<Layout>", b"<!-- OCR, pas la VT --><Layout>")
        c = monter(Path(d), verite=VT, nom_vt=nom_vt, alto_voisin=ocr,
                   pipeline_=chaine_filiale(brique), briques=[brique])
        s = c.score("region_detection")
        print(f"VT={nom_vt:12s} OCR lu=d1.xml  region_cer={c.comptes_region_cer()}  "
              f"region_detection applicability={s.applicability} stat={s.stat}")
        lines = [l for u in c.resultat.usage for l in u.steps] if hasattr(c.resultat, "usage") else []
        for u in getattr(c.resultat, "units", []) or []:
            pass
