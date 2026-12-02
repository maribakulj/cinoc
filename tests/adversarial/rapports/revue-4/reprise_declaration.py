"""preserves_region_ids dans la definition calculee : un record produit sous une
autre declaration ne se relit pas (resume) ; et en rescore ?"""
import tempfile
from pathlib import Path
from tests.adversarial.correspondance import _correspondance as C
from tests.adversarial.correspondance.test_ce_tranche_4_filiation import VT, _remplace_r2_par_h2
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.etape import _etape
orig = _etape.lancer
appels = []
def contenu(appel):
    appels.append(1)
    return C.transformation(_remplace_r2_par_h2)(appel)
with tempfile.TemporaryDirectory() as d:
    cache = Path(d) / "cache"
    for mode, declare in (("fresh", True), ("resume", False), ("resume", True), ("rescore", False)):
        n0 = len(appels)
        brique = C.brique_layout("ce_decl", contenu, entree=T.LAYOUT, declare=declare)
        try:
            c = C.monter(Path(d) / "w", verite=VT, pipeline_=C.chaine_filiale(brique), briques=[brique], cache=cache, mode=mode)
            print(f"{mode:8s} declare={declare!s:5s} execute={len(appels) - n0}  detection={c.score('region_detection').applicability}  "
                  f"inherited={[(l.step_id, l.layout_inherited) for u in c.resultat.usage for l in u.steps]}")
        except Exception as e:
            print(f"{mode:8s} declare={declare!s:5s} -> {type(e).__name__}: {str(e)[:160]}")
