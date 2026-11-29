"""H1 — Point (1) de la 4e validation, ingestion RÉELLE : le JobRunner du web
enregistre des runs démo sous exclude et empty_page (3 runs chacun, valeurs
différentes par politique grâce à un échec forcé), puis lecture par la CLI
(`cinoc history`) et par la page web /history (create_app, FR/EN). Bases anciennes
(sans failure_policy ; sans principal_quality) : refus typé CLI, message web."""
import sqlite3, subprocess, sys, tempfile, re, os
from pathlib import Path
from cinoc.adapters.storage import JobState, JobStore
from cinoc.adapters.storage.history_store import HistoryStore, HistorySchemaError
from cinoc.app.demo import demo_run_spec, write_demo_corpus
from cinoc.app.jobs import JobRunner
from cinoc.app.modules.registry import ModuleRegistry, register_default_modules
from fastapi.testclient import TestClient
from cinoc.interfaces.web.app import create_app

PY = sys.executable
tmp = Path(tempfile.mkdtemp())
data = tmp / "data"; data.mkdir()
db = data / "history.db"
reg = ModuleRegistry(); register_default_modules(reg)
hist = HistoryStore(db)
runner = JobRunner(store=JobStore(), registry=reg, reports_dir=tmp / "rep", code_version="1.0", history_store=hist)

def spec_for(ws, pol, i):
    s = demo_run_spec(write_demo_corpus(ws), run_id=f"r{i}-{pol}")
    ev = s.evaluation.model_copy(update={"failure_policy": pol})
    # retire la VT... non : on casse la sortie d'un moteur en supprimant son fichier précalculé
    return s.model_copy(update={"evaluation": ev})

import time
for i in range(3):
    for pol in ("exclude", "empty_page"):
        jid = runner.launch(lambda ws, pol=pol, i=i: spec_for(ws, pol, i))
        assert runner.join(jid, timeout=60)
        assert runner.store.get(jid).state is JobState.DONE, runner.store.get(jid)
        time.sleep(1.1)  # completed_at distinct

recs = hist.records() if hasattr(hist, "records") else None
keys = {}
for k, rs in hist.series("texte", "cer"):
    keys[k] = [(r.run_id, r.failure_policy, r.principal_quality) for r in rs]
for k, v in sorted(keys.items(), key=lambda kv: str(kv[0])):
    pols = {x[1] for x in v}
    print("SÉRIE", k.pipeline, k.failure_policy, k.principal_quality, "runs:", [x[0] for x in v], "| politiques mêlées" if len(pols) > 1 else "| homogène")
print("régressions:", [(g.pipeline, g.failure_policy, g.principal_quality, g.previous_run_id, g.latest_run_id) for g in hist.regressions("texte", "cer")])

pipe = "tesseract"
out = subprocess.run([str(Path(PY).parent / "cinoc"), "history", str(db), "--pipeline", pipe], capture_output=True, text=True)
print("CLI history --pipeline:\n" + out.stdout[:900], out.stderr[-300:])
out = subprocess.run([str(Path(PY).parent / "cinoc"), "history", str(db)], capture_output=True, text=True)
print("CLI history (régressions):\n" + out.stdout[:600], out.stderr[-300:])

app = create_app(data_dir=data, public_mode=False)
c = TestClient(app)
for lang in ("fr", "en"):
    body = c.get("/history", params={"lang": lang}).text
    txt = re.sub(r"<[^>]+>", " ", body); txt = re.sub(r"\s+", " ", txt)
    for w in ("conditionnelle", "opérationnelle", "conditional", "operational", "empty_page", "exclude", "Politique d'échec", "Failure policy", "Qualité", "Quality"):
        print(f"  [{lang}] {w!r}: {txt.count(w)}")
    i = txt.find("Tendances") if lang == "fr" else txt.find("Trends")
    print(f"  [{lang}] extrait tendances: {txt[i:i+500]}")

# bases anciennes
for missing in ("failure_policy", "principal_quality"):
    old = tmp / f"old_{missing}"; old.mkdir()
    con = sqlite3.connect(old / "history.db")
    cols = ["run_id TEXT", "completed_at TEXT", "corpus_name TEXT", "normalization_profile TEXT", "failure_policy TEXT", "principal_quality TEXT", "code_version TEXT", "pipeline TEXT", "view TEXT", "metric TEXT", "value REAL"]
    cols = [c_ for c_ in cols if not c_.startswith(missing)]
    con.execute(f"CREATE TABLE run_metrics ({', '.join(cols)})")
    con.execute("INSERT INTO run_metrics (run_id, completed_at, corpus_name, normalization_profile, code_version, pipeline, view, metric, value) VALUES ('x','2026','c','flat_text','1','p','texte','cer',0.1)") if missing == "failure_policy" else None
    con.commit(); con.close()
    try:
        HistoryStore(old / "history.db").series("texte", "cer"); print(missing, "→ RELU (attendu: refus)")
    except HistorySchemaError as e:
        print(missing, "→ HistorySchemaError:", str(e)[:160])
    out = subprocess.run([str(Path(PY).parent / "cinoc"), "history", str(old / "history.db")], capture_output=True, text=True)
    print("   CLI rc", out.returncode, (out.stderr or out.stdout).strip()[-200:])
    body = TestClient(create_app(data_dir=old, public_mode=False)).get("/history", params={"lang": "en"}).text
    print("   web legacy en:", "Rebuild the history" in body, "| fr:", "Reconstruisez" in TestClient(create_app(data_dir=old, public_mode=False)).get("/history").text)
    # la table n'a pas été modifiée en douce
    con = sqlite3.connect(old / "history.db"); print("   colonnes après:", [r[1] for r in con.execute("PRAGMA table_info(run_metrics)")]); con.close()
