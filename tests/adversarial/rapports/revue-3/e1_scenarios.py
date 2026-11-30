"""Deux scénarios synthétiques sous les deux politiques, dumpés pour r01, puis scellés,
relus et reproduits (égalité stricte) ; un scénario en resume (relu) aussi."""
import json, sys, tempfile
from pathlib import Path
from tests.adversarial.applicabilite_echecs._kit import (T, TextBrick, corpus, registry_with, step, pipeline, text_view, spec, fixed)
from cinoc.adapters.extension import AdapterStepError
from cinoc.app import run
from cinoc.app.resume import ResumeStore
from cinoc.app.archive import Archive
from cinoc.domain.usage import ResourceUsage
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
refs = {"d0": "le chat dort", "d1": "abcdefghij", "d2": "", "d3": "Ωmega ﬁn"}
def scen1():
    A = TextBrick("ce_A", fixed({"d0": "le chat dart", "d1": "abcdXfghij", "d2": "inv", "d3": "Ωmega fin"}), usage=ResourceUsage(tokens_in=10, tokens_out=5, duration_seconds=1.0))
    def b(doc):
        if doc == "d1": return AdapterStepError("refus", billed=ResourceUsage(tokens_in=3))
        return {"d0": "le chat dort", "d2": "", "d3": "omega"}[doc]
    B = TextBrick("ce_B", b, truncate=frozenset({"d3"}))
    return [A, B], [pipeline("pA", step("s", "ce_A")), pipeline("pB", step("s", "ce_B"))]
def scen2():
    A = TextBrick("ce_A", fixed({"d0": "le", "d1": "", "d2": "", "d3": "Ωmega ﬁn"}), partial=frozenset({"d0"}))
    C = TextBrick("ce_C", fixed({"d0": "le chat dort!!", "d1": "abcdefghij", "d2": "x", "d3": ""}))
    return [A, C], [pipeline("pA", step("s", "ce_A")), pipeline("pC", step("s", "ce_C"))]
for name, mk in (("s1", scen1), ("s2", scen2)):
    for pol in ("exclude", "empty_page"):
        base = Path(tempfile.mkdtemp(prefix=f"e1-{name}-{pol}-"))
        bricks, pipes = mk()
        (base / "corpus").mkdir(); c = corpus(base / "corpus", refs)
        sp = spec(c, pipes, [text_view(metrics=("cer", "wer", "char_accuracy"))], failure_policy=pol)
        r = run(sp, registry=registry_with(*bricks), code_version="ce", max_workers=1, resume_store=ResumeStore(base / "cache"))
        f = out / f"{name}_{pol}.json"; f.write_text(r.model_dump_json())
        a = Archive.seal(cache=base / "cache", spec=sp, result=r, destination=base / "arch")
        rel = Archive.open(base / "arch", anchor=a.root_fingerprint)
        same = rel.run_result.model_dump_json() == r.model_dump_json()
        try:
            rel.reproduce(); rep = "OK"
        except Exception as e: rep = f"{type(e).__name__}: {str(e)[:200]}"
        # resume (tout relu) puis scellement du run relu
        bricks2, _ = mk()
        r2 = run(sp, registry=registry_with(*bricks2), code_version="ce", max_workers=1, resume_store=ResumeStore(base / "cache"), mode="resume")
        f2 = out / f"{name}_{pol}_resume.json"; f2.write_text(r2.model_dump_json())
        try:
            a2 = Archive.seal(cache=base / "cache", spec=sp, result=r2, destination=base / "arch2"); a2.reproduce(); rep2 = "OK"
        except Exception as e: rep2 = f"{type(e).__name__}: {str(e)[:200]}"
        print(name, pol, "relecture identique:", same, "| reproduce:", rep, "| run relu scellé+reproduit:", rep2)
