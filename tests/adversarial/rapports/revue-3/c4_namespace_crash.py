"""Un record écrit par un processus qui a chargé fastapi (celui de `cinoc serve`)
fait planter la validation d'une reprise CLI : KeyError dans NameResolver.find."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from harness import BRICK, corpus, launch
base = Path(tempfile.mkdtemp(prefix="c4-")); pk = base / "pk"; pk.mkdir()
(pk / "ce_b1.py").write_text(BRICK.format(name="ce_b1", imports="", expr="'abc'", extra=""))
ns = base / "ns" / "ns_a" / "sub"; ns.mkdir(parents=True); (ns / "m.py").write_text("X = 1\n")
docs = corpus(base / "corpus")
cfg = {"path": [str(pk), str(base / "ns")], "bricks": [{"name": "ce_b1", "module": "ce_b1"}], "docs": docs, "steps": [{"id": "a", "adapter": "ce_b1"}], "cache": str(base / "cache")}
for label, pre in (("fastapi", ["fastapi"]), ("ns_a.sub.m (espace de noms imbriqué)", ["ns_a.sub.m"])):
    c = {**cfg, "cache": str(base / label.split()[0])}
    print(label, "fresh:", launch({**c, "preload": pre}).get("cer"))
    r = launch({**c, "mode": "resume"})
    print("   resume sans préchargement:", r.get("reread") or r.get("error") or r["crash"].strip().splitlines()[-1])
