"""A1 : deux runs de la même spec, deux processus d'histoires différentes, caches neufs :
même JSON hors horodatages, durées mesurées et environment_sha256 ; record_sha256 égaux."""
import json, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from harness import BRICK, corpus
base = Path(tempfile.mkdtemp(prefix="g2-")); pk = base / "pk"; pk.mkdir()
(pk / "ce_b1.py").write_text(BRICK.format(name="ce_b1", imports="", expr="'abd'", extra=""))
docs = corpus(base / "corpus")
src = (Path(__file__).parent / "pilot.py").read_text().replace('out["protocol"] = d["manifest"]["protocol"]["digest"]', 'out["full"] = d')
(base / "pilot3.py").write_text(src)
def go(pre, cache):
    cfg = {"path": [str(pk)], "bricks": [{"name": "ce_b1", "module": "ce_b1"}], "docs": docs, "steps": [{"id": "a", "adapter": "ce_b1"}], "cache": str(cache), "preload": pre}
    f = base / f"cfg{cache.name}.json"; f.write_text(json.dumps(cfg))
    p = subprocess.run([str(Path(__file__).parent.parent / "venv/bin/python"), "-P", str(base / "pilot3.py"), str(f)], capture_output=True, text=True, cwd="/")
    return json.loads([l for l in p.stdout.splitlines() if l.startswith("@@")][0][2:])["full"]
a = go([], base / "c1"); b = go(["PIL.Image", "yaml", "fastapi", "lxml.etree", "scipy.optimize"], base / "c2")
def strip(x, path=""):
    if isinstance(x, dict):
        return {k: strip(v, path + "/" + k) for k, v in x.items() if k not in ("started_at", "completed_at", "duration_seconds", "environment_sha256", "timestamp")}
    if isinstance(x, list): return [strip(v, path) for v in x]
    return x
sa, sb = strip(a), strip(b)
def diff(x, y, p=""):
    if type(x) != type(y): print("diff", p, str(x)[:80], str(y)[:80]); return
    if isinstance(x, dict):
        for k in sorted(set(x) | set(y)): diff(x.get(k), y.get(k), p + "/" + k)
    elif isinstance(x, list):
        if len(x) != len(y): print("diff len", p); return
        for i, (u, v) in enumerate(zip(x, y)): diff(u, v, f"{p}[{i}]")
    elif x != y: print("diff", p, str(x)[:80], "||", str(y)[:80])
diff(sa, sb)
print("JSON identique hors champs exclus:", sa == sb)
print("record_sha256 égaux:", [s["record_sha256"] for l in a["usage"] for s in l["steps"]] == [s["record_sha256"] for l in b["usage"] for s in l["steps"]])
