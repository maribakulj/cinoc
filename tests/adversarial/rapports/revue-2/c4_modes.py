"""Points 4 et 5 : modes, répétitions, reread/produced_in ; échec aval, facture,
préfixe ; annulation (record step_cancelled durable, aval, file arrêtée)."""
from __future__ import annotations
import hashlib, json, os, tempfile, threading
from pathlib import Path
from cinoc.app import run
from cinoc.app.resume import ResumeStore
from cinoc.domain.usage import ResourceUsage
from cinoc.domain.errors import RunCancelledError
from cinoc.pipeline.params import Param
from cinoc.pipeline.run_control import RunControl
from tests.adversarial.applicabilite_echecs._kit import corpus, spec, text_view, per_document
from tests.adversarial.etape._etape import Brique, avec_params, etape, pipeline, registre, avec_kwargs, avec_run_id, echoue, T

def snap(d: Path):
    return {str(p.relative_to(d)): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) for p in sorted(d.rglob("*")) if p.is_file()}

tmp = Path(tempfile.mkdtemp())
c = corpus(tmp, {"d1": "le chat", "d2": "le chien"})
OP = avec_params(Param("timeout", "int", "t", "t", default=5, affects_output=False))
ok = OP("ce_ok", lambda a: "le chat" if a.document_id == "d1" else "le chien")
tr = Brique("ce_tr", lambda a: "le ch", troncature=lambda a: "max_tokens")
state = {"pa": 0, "fa": 0}
pa = OP("ce_pa", lambda a: "le c", partielle=lambda a: "région perdue")
def fa_contenu(a):
    state["fa"] += 1
    from cinoc.adapters.extension import AdapterStepError
    return AdapterStepError("refus", billed=ResourceUsage(tokens_in=7)) if a.document_id == "d1" else "le chien"
fa = Brique("ce_fa", fa_contenu)
corr = Brique("ce_corr", lambda a: a.entree(T.RAW_TEXT).decode().upper(), in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT, usage=ResourceUsage(tokens_in=100, tokens_out=50))
pipes = [pipeline("P_ok", etape("s", ok), etape("c", corr)), pipeline("P_tr", etape("s", tr)), pipeline("P_pa", etape("s", pa)), pipeline("P_fa", etape("s", fa), etape("c", corr))]
views = [text_view("v_s", target_step="s"), text_view("v_c", candidates=(T.CORRECTED_TEXT,))]
s0 = avec_run_id(spec(c, pipes, views), "run1")
bricks = [ok, tr, pa, fa, corr]
reg = lambda: registre(*bricks)
cache = tmp / "cache"
def calls(): return {b.name: len(b.appels) for b in bricks}
def reset():
    for b in bricks: b.appels.clear()
def go(s, mode, rep=0, ctrl=None, workers=1):
    reset()
    return run(s, registry=reg(), code_version="ce", resume_store=ResumeStore(cache), mode=mode, repetition_id=rep, max_workers=workers, control=ctrl)
def lines(r):
    return {(u.pipeline, u.document_id): [(l.step_id, l.outcome, l.reread, l.produced_in) for l in u.steps] for u in r.usage}

r1 = go(s0, "resume"); print("1 resume(vide) appels", calls())
r2 = go(avec_run_id(s0, "run2"), "resume"); print("2 resume appels", calls())
L = lines(r2)
print("   P_ok d1", L[("P_ok", "d1")]); print("   P_tr d1", L[("P_tr", "d1")]); print("   P_pa d1", L[("P_pa", "d1")]); print("   P_fa d1", L[("P_fa", "d1")]); print("   P_fa d2", L[("P_fa", "d2")])
s_op = avec_kwargs(avec_run_id(s0, "run3"), "ce_pa", timeout=600)
s_op = avec_kwargs(s_op, "ce_ok", timeout=600)
r3 = go(s_op, "resume"); print("3 resume réglage op relevé appels", calls())
before = snap(cache)
r4 = go(avec_run_id(s0, "run4"), "rescore"); print("4 rescore appels", calls(), "| disque inchangé :", snap(cache) == before)
print("   rescore P_fa d1", lines(r4)[("P_fa", "d1")], "P_pa", lines(r4)[("P_pa", "d1")])
r5 = go(avec_run_id(s0, "run5"), "fresh"); print("5 fresh appels", calls())
r6 = go(avec_run_id(s0, "run6"), "resume", rep=1); print("6 resume rep=1 appels", calls(), lines(r6)[("P_ok", "d1")])
r7 = go(avec_run_id(s0, "run7"), "resume", rep=1); print("7 resume rep=1 appels", calls(), lines(r7)[("P_ok", "d1")])
try:
    go(avec_run_id(s0, "run8"), "rescore", rep=2); print("8 rescore rep=2 : OK ?!")
except Exception as e: print("8 rescore rep=2 :", type(e).__name__)
# 5. F2/A12 : P_fa d1 : s échoue -> c not reached ; v_s step_failed ; v_c step_not_reached ; économie
for v in ("v_s", "v_c"):
    m = per_document(r1, "P_fa", "d1", view=v)
    print(f"   F2 {v} P_fa d1 : availability={m.availability} value={m.value}")
u = next(u for u in r1.usage if (u.pipeline, u.document_id) == ("P_fa", "d1"))
print("   facture unité P_fa d1 :", u.usage.tokens_in, "| steps", [(l.step_id, l.usage.tokens_in) for l in u.steps])
for a in r1.analyses:
    if type(a.payload).__name__ == "EconomicsPayload":
        d = json.loads(a.model_dump_json())
        rows = d["payload"].get("rows") or d["payload"].get("pipelines") or d["payload"]
        print("   ECO", {k: v for k, v in d.items() if k != "payload"}, json.dumps(rows, ensure_ascii=False)[:900])
