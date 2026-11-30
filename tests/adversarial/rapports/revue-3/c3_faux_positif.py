import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from harness import BRICK, corpus, launch
base = Path(tempfile.mkdtemp(prefix="c3-")); pk = base / "pk"; pk.mkdir()
(pk / "ce_b1.py").write_text(BRICK.format(name="ce_b1", imports="", expr="'abc'", extra=""))
docs = corpus(base / "corpus")
cfg = {"path": [str(pk)], "bricks": [{"name": "ce_b1", "module": "ce_b1"}], "docs": docs, "steps": [{"id": "a", "adapter": "ce_b1"}], "cache": str(base / "cache")}
print("fresh (process A preload fastapi,uvicorn,hypothesis)", launch({**cfg, "preload": ["fastapi", "uvicorn", "hypothesis", "cinoc.interfaces.web"]}).get("cer"))
print("resume process B (rien préchargé)", launch({**cfg, "mode": "resume"}).get("reread"))
print("resume process B, cwd différent", launch({**cfg, "mode": "resume"}, cwd="/tmp").get("reread"))
# deux étapes : ordre inversé
cfg2 = {**cfg, "cache": str(base/"cache2"), "steps": [{"id": "a", "adapter": "ce_b1"}, {"id": "b", "adapter": "ce_b2"}], "bricks": [{"name": "ce_b1", "module": "ce_b1"}, {"name": "ce_b2", "module": "ce_b2"}]}
(pk / "ce_b2.py").write_text(BRICK.format(name="ce_b2", imports="import json, email.mime.text", expr="'abc'", extra=""))
print("2 étapes fresh", launch(cfg2).get("cer"))
print("2 étapes resume", launch({**cfg2, "mode": "resume"}).get("reread"))
cfg3 = {**cfg2, "steps": list(reversed(cfg2["steps"]))}
print("2 étapes ordre inversé resume (clé différente ?)", launch({**cfg3, "mode": "resume"}).get("reread"))
print(launch({**cfg, "mode": "resume"}))
