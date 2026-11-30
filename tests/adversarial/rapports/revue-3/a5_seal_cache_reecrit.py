"""Sceller un RunResult depuis un cache réécrit depuis (moteur non déterministe, run
fresh ultérieur sous la même clé) : l'archive associe-t-elle au résultat des sorties
qu'il n'a pas notées ?"""
import itertools, json, tempfile
from pathlib import Path
from tests.adversarial.identite._identite import monter_campagne, lancer, Brique, SORTIES_2
from tests.adversarial.etape._etape import par_document
from cinoc.app.archive import Archive
from cinoc.domain.errors import CinocError
base = Path(tempfile.mkdtemp(prefix="a5-"))
camp = monter_campagne(base / "c")  # R1 : p1 d1 = abcdefghiX (CER 0.1)
autre = {"d1": "zzzzzzzzzz", "d2": "klmnopqrst"}
r2 = lancer(camp.spec, [Brique("ce_moteur_1", par_document(autre)), Brique("ce_moteur_2", par_document(SORTIES_2))], cache=camp.cache, mode="fresh")
print("R2 réécrit le cache sous les mêmes clés:", [s.lookup_key for s in r2.usage[0].steps] == [s.lookup_key for s in camp.resultat.usage[0].steps])
try:
    a = Archive.seal(cache=camp.cache, spec=camp.spec, result=camp.resultat, destination=base / "arch")
    print("seal de R1 depuis le cache réécrit : ACCEPTÉ")
    v = Archive.open(base / "arch", anchor=a.root_fingerprint); print("open/verify : ACCEPTÉ", v.verdict)
    obs = json.loads((base / "arch/data/observations.json").read_text())
    u = next(u for u in obs["units"] if u["pipeline"] == "p1" and u["document_id"] == "d1")
    art = next(iter(u["steps"][0]["artifacts"].values()))
    print("sortie archivée p1/d1 :", (base / "arch/data" / art["uri"]).read_text(), "| CER publié:", next(x for x in camp.resultat.documents if x.pipeline=="p1" and x.document_id=="d1").scores[0].value)
    try:
        v.reproduce(); print("reproduce : ACCEPTÉ")
    except CinocError as e: print("reproduce : refusé —", str(e)[:120])
except CinocError as e:
    print("seal refusé:", type(e).__name__, str(e)[:200])
