import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from harness import BRICK, corpus, launch
import subprocess, os
base = Path(tempfile.mkdtemp(prefix="g1-")); pk = base / "pk"; pk.mkdir()
(pk / "ce_b1.py").write_text(BRICK.format(name="ce_b1", imports="", expr="'abd'", extra=""))
docs = corpus(base / "corpus")
# pilot variant that dumps the full manifest
src = (Path(__file__).parent / "pilot.py").read_text().replace('out["protocol"] = d["manifest"]["protocol"]["digest"]', 'out["manifest"] = d["manifest"]; out["documents"] = d["documents"]')
(base / "pilot2.py").write_text(src)
def go(pre, cache):
    cfg = {"path": [str(pk)], "bricks": [{"name": "ce_b1", "module": "ce_b1"}], "docs": docs, "steps": [{"id": "a", "adapter": "ce_b1"}], "cache": str(cache), "preload": pre}
    f = base / "cfg.json"; f.write_text(json.dumps(cfg))
    p = subprocess.run([str(Path(__file__).parent.parent / "venv/bin/python"), "-P", str(base / "pilot2.py"), str(f)], capture_output=True, text=True, cwd="/")
    return json.loads([l for l in p.stdout.splitlines() if l.startswith("@@")][0][2:])
a = go([], base / "c1"); b = go(["PIL.Image", "yaml", "fastapi", "lxml.etree", "scipy.optimize", "numpy.linalg"], base / "c2")
for k in sorted(set(a["manifest"]) | set(b["manifest"])):
    if k in ("started_at", "completed_at"): continue
    if a["manifest"].get(k) != b["manifest"].get(k):
        print("diffère:", k, json.dumps(a["manifest"].get(k))[:150], "||", json.dumps(b["manifest"].get(k))[:150])
print("documents identiques:", a["documents"] == b["documents"])
