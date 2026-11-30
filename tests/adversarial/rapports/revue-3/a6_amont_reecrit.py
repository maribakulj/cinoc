"""D2 bis : le cache est réécrit sur l'étape AMONT seulement ; l'étape notée garde
ses octets (correcteur qui écrase la casse). Le scellement de R1 archive-t-il une
sortie amont que R1 n'a pas consommée ?"""
import json, tempfile
from pathlib import Path
from tests.adversarial.applicabilite_echecs._kit import corpus, spec, text_view
from tests.adversarial.etape._etape import Brique, etape, pipeline, lancer, T
from cinoc.app.archive import Archive
from cinoc.domain.errors import CinocError
tmp = Path(tempfile.mkdtemp(prefix="a6-")); (tmp / "c").mkdir()
sortie = {"v": "LE CHAT"}
ocr = Brique("ce_ocr", lambda a: sortie["v"])
corr = Brique("ce_corr", lambda a: a.entree(T.RAW_TEXT).decode().lower(), in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT)
s = spec(corpus(tmp / "c", {"d1": "le chat"}), [pipeline("P", etape("o", ocr), etape("c", corr))], [text_view("v", candidates=(T.CORRECTED_TEXT,))], analyses=("correction",))
r1 = lancer(s, [ocr, corr], cache=tmp / "cache", mode="fresh")
sortie["v"] = "Le Chat"   # moteur non déterministe : même clé, autre sortie amont
r2 = lancer(s, [ocr, corr], cache=tmp / "cache", mode="fresh")
print("clé amont identique:", r1.usage[0].steps[0].lookup_key == r2.usage[0].steps[0].lookup_key, "| clé aval identique:", r1.usage[0].steps[1].lookup_key == r2.usage[0].steps[1].lookup_key)
try:
    a = Archive.seal(cache=tmp / "cache", spec=s, result=r1, destination=tmp / "arch")
    obs = json.loads((tmp / "arch/data/observations.json").read_text())
    st = obs["units"][0]["steps"]
    amont = (tmp / "arch/data" / next(iter(st[0]["artifacts"].values()))["uri"]).read_text()
    print("seal de R1 : ACCEPTÉ ; sortie amont archivée =", repr(amont), "(R1 a consommé 'LE CHAT')")
    Archive.open(tmp / "arch", anchor=a.root_fingerprint).reproduce(); print("reproduce : ACCEPTÉ")
except CinocError as e:
    print("refusé :", type(e).__name__, str(e)[:200])
rel = Archive.open(tmp / "arch", anchor=a.root_fingerprint)
rs = rel.rescore()
k1 = {x.payload.kind: json.loads(x.payload.model_dump_json()) for x in r1.analyses}
k2 = {x.payload.kind: json.loads(x.payload.model_dump_json()) for x in rs.analyses}
print("analyses:", sorted(k1))
for k in sorted(k1):
    if k1[k] != k2.get(k):
        print("analyse différente après rescore de l'archive :", k, json.dumps(k1[k])[:300], "\n   ->", json.dumps(k2.get(k))[:300])
