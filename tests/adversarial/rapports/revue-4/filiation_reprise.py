"""Une filiation reelle survit-elle a la reprise (resume) et au rescore ?"""
import tempfile
from pathlib import Path
from tests.adversarial.correspondance import _correspondance as C
from tests.adversarial.correspondance.test_ce_tranche_4_filiation import VT, _remplace_r2_par_h2
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.etape import _etape
orig = _etape.lancer
with tempfile.TemporaryDirectory() as d:
    cache = Path(d) / "cache"
    for mode in ("fresh", "resume", "rescore"):
        brique = C.brique_layout("ce_rep", C.transformation(_remplace_r2_par_h2), entree=T.LAYOUT, declare=True)
        c = C.monter(Path(d) / "w", verite=VT, pipeline_=C.chaine_filiale(brique), briques=[brique], cache=cache, mode=mode)
        print(mode, "region_detection", c.score("region_detection").applicability, "region_cer", c.comptes_region_cer(),
              "layout_inherited", [(l.step_id, l.layout_inherited) for u in c.resultat.usage for l in u.steps])
