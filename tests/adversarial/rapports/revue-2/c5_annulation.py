"""Point 5 : annulation pendant l'étape 2 de l'unité 1 (deux workers, 6 unités) :
record step_cancelled durable avec sa facture, aval sans record, file arrêtée ;
puis `rescore` de l'archive (toutes les unités commencées) et rendu du rapport."""
import json, tempfile, threading, time
from pathlib import Path
from cinoc.app import run
from cinoc.app.resume import ResumeStore
from cinoc.domain.errors import RunCancelledError
from cinoc.domain.usage import ResourceUsage
from cinoc.pipeline.run_control import RunControl
from tests.adversarial.applicabilite_echecs._kit import corpus, spec, text_view
from tests.adversarial.etape._etape import Brique, etape, pipeline, registre, T
tmp = Path(tempfile.mkdtemp())
def build(ndocs):
    return corpus(tmp / f"c{ndocs}", {f"d{i}": "le chat" for i in range(ndocs)})
ctrl = RunControl()
def corr_fn(a):
    if a.document_id == "d0":
        ctrl.trigger_cancel()
        raise RunCancelledError("stop", billed=ResourceUsage(tokens_in=42))
    time.sleep(0.05)
    return a.entree(T.RAW_TEXT).decode().upper()
ocr = Brique("ce_ocr", lambda a: "le chat")
corr = Brique("ce_corr", corr_fn, in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT)
fin = Brique("ce_fin", lambda a: a.entree(T.CORRECTED_TEXT).decode(), in_type=T.CORRECTED_TEXT, out_type=T.CORRECTED_TEXT)
for ndocs, workers in ((6, 2), (1, 1)):
    (tmp / f"c{ndocs}").mkdir(parents=True, exist_ok=True)
    c = build(ndocs); ctrl = RunControl()
    for b in (ocr, corr, fin): b.appels.clear()
    s = spec(c, [pipeline("P", etape("ocr", ocr), etape("corr", corr), etape("fin", fin))], [text_view("v", candidates=(T.CORRECTED_TEXT,)), text_view("v_ocr", target_step="ocr")])
    cache = tmp / f"cache{ndocs}"
    try:
        run(s, registry=registre(ocr, corr, fin), code_version="ce", resume_store=ResumeStore(cache), mode="resume", control=ctrl, max_workers=workers)
        print("pas d'annulation ?!")
    except RunCancelledError as e:
        print(f"[{ndocs} docs, {workers} workers] annulé ; appels ocr={ocr.documents} corr={corr.documents} fin={fin.documents}")
    recs = [json.loads(f.read_text()) for f in (cache / "records").glob("*.json")]
    for r in recs:
        if r["outcome"] == "failed":
            print("   record", r["step_id"], r["reason"], "facture", r["usage"].get("tokens_in"), r["message"])
    print("   records par étape :", sorted((r["step_id"], r["outcome"]) for r in recs))
    if ndocs == 1:
        from cinoc.reports.renderer import default_report_renderer
        import cinoc.interfaces._run_summary as rs
        rr = run(s, registry=registre(Brique("ce_ocr", lambda a: 1/0), Brique("ce_corr", lambda a: 1/0, in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT), Brique("ce_fin", lambda a: 1/0, in_type=T.CORRECTED_TEXT, out_type=T.CORRECTED_TEXT)), code_version="ce", resume_store=ResumeStore(cache), mode="rescore", max_workers=1)
        u = rr.usage[0]; print("   rescore : unité", u.outcome, u.reason, [(l.step_id, l.outcome, l.reason) for l in u.steps])
        m = {d.view: d for d in rr.documents}
        print("   v (fin) :", m["v"].metrics[0].availability if hasattr(m["v"], "metrics") else "?", "| v_ocr :", m["v_ocr"].metrics[0].availability if hasattr(m["v_ocr"], "metrics") else "?")
        for fn, label in ((lambda: default_report_renderer().render(rr, lang="fr"), "rapport"), (lambda: rs.unit_summary([rr]), "résumé CLI")):
            try: fn(); print("  ", label, ": OK")
            except Exception as e: print("  ", label, ":", type(e).__name__, e)
