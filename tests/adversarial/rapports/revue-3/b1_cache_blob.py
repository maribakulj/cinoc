"""Un blob du cache altéré en place : un resume le relit-il sans le vérifier ?"""
import json, tempfile, logging
from pathlib import Path
from tests.adversarial.identite._identite import monter_campagne, lancer, SORTIES_1, SORTIES_2, Brique
from tests.adversarial.etape._etape import par_document
from cinoc.app.archive import Archive
from cinoc.domain.errors import CinocError
base = Path(tempfile.mkdtemp(prefix="b1-"))
camp = monter_campagne(base / "c")
def cer(res):
    return {(p.name, d.document_id): [s.value for s in d.scores] for p in res.pipelines for d in p.documents} if hasattr(res.pipelines[0], "documents") else None
print("pipelines fields:", list(type(camp.resultat.pipelines[0]).model_fields))
d0 = json.loads(camp.resultat.model_dump_json())
# find blob containing SORTIES_1['d1'] = abcdefghiX
blobs = list((camp.cache / "blobs").iterdir())
target = next(b for b in blobs if b.read_bytes() == b"abcdefghiX")
target.write_bytes(b"abcdefghij")  # made perfect
calls = []
briques = [Brique("ce_moteur_1", par_document(SORTIES_1)), Brique("ce_moteur_2", par_document(SORTIES_2))]
import os; res = lancer(camp.spec, briques, cache=camp.cache, mode=os.environ.get("MODE","resume"))
d1 = json.loads(res.model_dump_json())
def scores(d):
    out = {}
    for doc in d["documents"]:
        for k, v in doc.items():
            pass
    return json.dumps(d["pipelines"], sort_keys=True)[:0]
print("reread lines:", [(l["pipeline"], l["document_id"], [s["reread"] for s in l["steps"]]) for l in d1["usage"]])
# print the CER values
def find_cer(d):
    out=[]
    def walk(x, path=""):
        if isinstance(x, dict):
            if x.get("metric_name") == "cer" or x.get("name") == "cer":
                out.append((path, x.get("value")))
            for k,v in x.items(): walk(v, path+"/"+k)
        elif isinstance(x, list):
            for i,v in enumerate(x): walk(v, path+f"[{i}]")
    walk(d); return out
print("avant:", [v for p,v in find_cer(d0)][:8])
print("après:", [v for p,v in find_cer(d1)][:8])
# sealing from the altered cache
try:
    Archive.seal(cache=camp.cache, spec=camp.spec, result=res, destination=base/"arch")
    print("seal du run relu sur blob altéré : ACCEPTÉ")
except CinocError as e:
    print("seal refusé:", type(e).__name__, str(e)[:150])
print(json.dumps(d0["documents"][0], sort_keys=True)[:600])
def cers(d):
    return [(x["document_id"], x.get("pipeline"), [(s.get("metric"), s.get("value"), s.get("observation_id","")[:8]) for s in x.get("scores", [])]) for x in d["documents"]]
print("avant", cers(d0)); print("après", cers(d1))
print("modified_during_run", d1["manifest"]["modified_during_run"])
