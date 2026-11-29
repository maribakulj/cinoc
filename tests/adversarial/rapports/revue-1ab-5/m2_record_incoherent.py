"""M2 — HistoryRecord accepte-t-il une qualité contraire à la politique, ou une valeur
hors domaine ? Que rend /history (StrictUndefined) sur une telle ligne ?"""
import tempfile, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
from cinoc.adapters.storage.history_store import HistoryRecord, HistoryStore
from fastapi.testclient import TestClient
from cinoc.interfaces.web.app import create_app
for pol, q in (("exclude", "operational"), ("autre", "inconnue")):
    d = Path(tempfile.mkdtemp())
    s = HistoryStore(d / "history.db")
    s.add([HistoryRecord(run_id="r", completed_at="2026-01-01T00:00:00+00:00", corpus_name="c", normalization_profile=None,
                         failure_policy=pol, principal_quality=q, code_version="1", pipeline="p", view="texte", metric="cer", value=0.1)])
    print(pol, q, "→ enregistré :", [(k.failure_policy, k.principal_quality) for k, _ in s.series("texte", "cer")])
    r = TestClient(create_app(data_dir=d, public_mode=False), raise_server_exceptions=False).get("/history")
    print("   /history :", r.status_code)
