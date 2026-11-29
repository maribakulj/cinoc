"""(c) étendu, 29/11 : « l'historique et la variance du web suivent une seule quantité
à travers les runs : ils nomment la qualité et la politique qu'ils suivent ».
Deux runs du même corpus/pipeline/vue, l'un sous exclude, l'autre sous empty_page
(v4 régénéré), enregistrés dans un HistoryStore : une série ou deux ? la politique
est-elle portée par la ligne d'historique ? la page /history la nomme-t-elle ?"""
import sys, tempfile, dataclasses
from pathlib import Path
from cinoc.app.results import load_run_result
from cinoc.app.history import record_run, series_insight
from cinoc.adapters.storage.history_store import HistoryStore, HistoryRecord
print("champs HistoryRecord :", [f.name for f in dataclasses.fields(HistoryRecord)])
with tempfile.TemporaryDirectory() as t:
    store = HistoryStore(Path(t) / "h.sqlite")
    for i, f in enumerate(sys.argv[1:]):
        r = load_run_result(f)
        r = r.model_copy(update={"manifest": r.manifest.model_copy(update={"run_id": f"run{i}-{r.manifest.failure_policy}"})})
        record_run(store, r)
    for key, recs in store.series("texte", "cer", pipeline="A"):
        print("série", key, [(x.run_id, round(x.value, 4)) for x in recs])
with tempfile.TemporaryDirectory() as t:
    store = HistoryStore(Path(t) / "h.sqlite")
    for i, f in enumerate(sys.argv[1:]):
        r = load_run_result(f)
        m = r.manifest
        r = r.model_copy(update={"manifest": m.model_copy(update={"run_id": f"run{i}-{m.failure_policy}", "completed_at": m.completed_at.replace(day=1 + i)})})
        record_run(store, r)
    print("régressions :", [(g.pipeline, g.metric, g.previous_run_id, g.latest_run_id) for g in store.regressions("texte", "cer")] if hasattr(store, "regressions") else "n/a")
