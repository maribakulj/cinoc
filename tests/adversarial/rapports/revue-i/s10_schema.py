"""S10 : un RunResult v7 est refusé proprement ; un v7 réétiqueté 8 aussi ?"""
import json, sys, tempfile, traceback
from pathlib import Path
from cinoc.app.results import load_run_result
src = Path(sys.argv[1])
try:
    load_run_result(src); print("v7 : ACCEPTÉ (attendu : refus)")
except Exception as exc:
    print("v7 :", type(exc).__name__, "—", str(exc)[:300])
raw = json.loads(src.read_text()); raw["schema_version"] = 8
tmp = Path(tempfile.mkdtemp()) / "v7as8.json"; tmp.write_text(json.dumps(raw))
try:
    load_run_result(tmp); print("v7 réétiqueté 8 : ACCEPTÉ")
except Exception as exc:
    print("v7 réétiqueté 8 :", type(exc).__name__, "—", str(exc)[:200].replace("\n", " "))
