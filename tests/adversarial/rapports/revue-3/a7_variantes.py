"""Variantes de D2-bis : (V1) records relus d'un run antérieur puis cache réécrit ;
(V3) étape aval NON notée réécrite (vue sur l'étape amont) ; (V5) record réécrit à
contenu égal mais autre produced_in/environnement (qualification, accepté)."""
import json, tempfile
from pathlib import Path
from tests.adversarial.applicabilite_echecs._kit import corpus, spec, text_view
from tests.adversarial.etape._etape import Brique, etape, pipeline, lancer, T, avec_run_id
from cinoc.app.archive import Archive
from cinoc.domain.errors import CinocError
def seal(tmp, r, s, name):
    try:
        a = Archive.seal(cache=tmp / "cache", spec=s, result=r, destination=tmp / name)
        Archive.open(tmp / name, anchor=a.root_fingerprint).reproduce(); return "ACCEPTÉ (+reproduce)"
    except CinocError as e: return "refusé: " + str(e)[:110]
def mk(tmp, target=None):
    (tmp / "c").mkdir()
    st = {"o": "LE CHAT", "c": "x"}
    ocr = Brique("ce_ocr", lambda a: st["o"])
    corr = Brique("ce_corr", lambda a: st["c"], in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT)
    v = text_view("v", candidates=(T.RAW_TEXT,), target_step="o") if target else text_view("v", candidates=(T.CORRECTED_TEXT,))
    s = spec(corpus(tmp / "c", {"d1": "le chat"}), [pipeline("P", etape("o", ocr), etape("c", corr))], [v])
    return st, [ocr, corr], s
# V1
tmp = Path(tempfile.mkdtemp(prefix="a7v1-")); st, br, s = mk(tmp)
r0 = lancer(avec_run_id(s, "R0"), br, cache=tmp / "cache", mode="fresh")
r1 = lancer(avec_run_id(s, "R1"), br, cache=tmp / "cache", mode="resume")
print("V1 R1 relit tout:", all(x.reread for l in r1.usage for x in l.steps))
st["o"] = "Le Chat"; lancer(avec_run_id(s, "R2"), br, cache=tmp / "cache", mode="fresh")
print("V1 seal R1 après réécriture:", seal(tmp, r1, avec_run_id(s, "R1"), "a1"))
# V3 : vue sur l'amont, l'aval (non noté) réécrit
tmp = Path(tempfile.mkdtemp(prefix="a7v3-")); st, br, s = mk(tmp, target=True)
r1 = lancer(s, br, cache=tmp / "cache", mode="fresh")
st["c"] = "y"; lancer(s, br, cache=tmp / "cache", mode="fresh")
print("V3 seal R1 (aval non noté réécrit):", seal(tmp, r1, s, "a3"))
# V5 : réécriture à contenu identique par un autre run
tmp = Path(tempfile.mkdtemp(prefix="a7v5-")); st, br, s = mk(tmp)
r1 = lancer(avec_run_id(s, "R1"), br, cache=tmp / "cache", mode="fresh")
lancer(avec_run_id(s, "R2"), br, cache=tmp / "cache", mode="fresh")
res = seal(tmp, r1, avec_run_id(s, "R1"), "a5"); print("V5 seal R1 (cache réécrit à contenu égal par R2):", res)
if res.startswith("ACCEPTÉ"):
    obs = json.loads((tmp / "a5/data/observations.json").read_text())
    print("   produced_in archivé:", [x["produced_in"] for x in obs["units"][0]["steps"]], "| R1 publie:", [x.produced_in for x in r1.usage[0].steps])
    rs = Archive.open(tmp / "a5").rescore()
    print("   historique d'un rescore de l'archive attribué à:", [h.produced_in for h in rs.usage[0].historical_usage])
