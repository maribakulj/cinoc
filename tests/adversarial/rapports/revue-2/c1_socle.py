"""Critère de fin (tranche 2) : tesseract -> deskew -> tesseract RÉEL, avec
injection de panne (SIGKILL) à des points variés de la séquence P14.

usage : c1_socle.py CORPUS CACHE|- MODE LOG [KILL] [WORKERS]
KILL : replace:N | fsync:N | exec_end:N | blob_tmp:N | none
Écrit sur stdout un JSON {vue: {doc: cer}} + reread/produced_in par étape.
"""
from __future__ import annotations
import json, os, signal, sys
from pathlib import Path

corpus_dir, cache, mode, log = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4])
kill = sys.argv[5] if len(sys.argv) > 5 else "none"
workers = int(sys.argv[6]) if len(sys.argv) > 6 else 1

def note(line: str) -> None:
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    import time as _t; os.write(fd, (line + f" {_t.time():.3f}\n").encode()); os.fsync(fd); os.close(fd)

def ensure_corpus() -> None:
    if (corpus_dir / "done").exists():
        return
    from PIL import Image, ImageDraw, ImageFont
    corpus_dir.mkdir(parents=True, exist_ok=True)
    lignes = [
        ("Le Petit Journal, douze mars 1894.", "On annonce de Boulogne-sur-Mer que"),
        ("La Gazette de France, mardi matin.", "Les nouvelles de Paris sont bonnes"),
        ("Journal des Debats, vingt avril.", "Le ministre a parle hier au soir"),
        ("Le Temps, edition du dimanche.", "Une tempete a frappe les cotes"),
    ]
    for i, (a, b) in enumerate(lignes):
        page = Image.new("L", (1400, 360), 255)
        d = ImageDraw.Draw(page)
        f = ImageFont.load_default(size=44)
        d.text((40, 60), a, fill=0, font=f); d.text((40, 180), b, fill=0, font=f)
        page.rotate(7.0 + i, expand=True, fillcolor=255).save(corpus_dir / f"p{i}.png")
        (corpus_dir / f"p{i}.gt.txt").write_text(a + "\n" + b, encoding="utf-8")
    (corpus_dir / "done").write_text("1")

ensure_corpus()

import cinoc.app.resume as resume_mod
from cinoc.adapters.ocr.tesseract import TesseractAdapter
from cinoc.adapters.preprocess.image_prep import ImagePreprocessor

counters = {"replace": 0, "fsync": 0, "exec_end": 0, "blob_tmp": 0}
kind, _, nth = kill.partition(":")
nth_i = int(nth) if nth else -1

def maybe_kill(what: str) -> None:
    counters[what] += 1
    if kind == what and counters[what] == nth_i:
        note(f"KILL {what} {nth_i}")
        os.kill(os.getpid(), signal.SIGKILL)

class OsProxy:
    def __getattr__(self, n):
        return getattr(os, n)
    def replace(self, a, b):
        # tue AVANT ou APRÈS selon parité : impairs avant, pairs après
        if kind == "replace" and counters["replace"] + 1 == nth_i and nth_i % 2 == 1:
            note(f"KILL before-replace {a} -> {b}"); os.kill(os.getpid(), signal.SIGKILL)
        os.replace(a, b)
        note(f"REPLACE {Path(b).parent.name}/{Path(b).name}")
        maybe_kill("replace")
    def fsync(self, fd):
        os.fsync(fd); maybe_kill("fsync")
resume_mod.os = OsProxy()  # type: ignore[assignment]

def wrap(cls):
    orig = cls.execute
    def execute(self, inputs, params, context, control):
        step = Path(context.workspace_uri).name if context.workspace_uri else "?"
        note(f"BEGIN {step} {context.document_id}")
        out = orig(self, inputs, params, context, control)
        note(f"END {step} {context.document_id}")
        maybe_kill("exec_end")
        return out
    cls.execute = execute
wrap(TesseractAdapter); wrap(ImagePreprocessor)

from cinoc.app.orchestrator import run
from cinoc.app.modules.registry import ModuleRegistry
from cinoc.app.modules import register_default_modules
from cinoc.app.resume import ResumeStore
from cinoc.domain.artifacts import ArtifactType as T
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec
from cinoc.domain.evaluation import EvaluationSpec
from tests.adversarial.applicabilite_echecs._kit import text_view

docs = tuple(
    DocumentRef(id=f"p{i}", image_uri=str(corpus_dir / f"p{i}.png"),
                ground_truths=(GroundTruthRef(type=T.RAW_TEXT, uri=str(corpus_dir / f"p{i}.gt.txt")),))
    for i in range(4))
ocr = dict(kind="ocr", adapter_name="tesseract:fra", input_types=(T.IMAGE,), output_types=(T.RAW_TEXT,))
chaine = PipelineSpec(name="ablation_deskew", initial_inputs=(T.IMAGE,), steps=(
    PipelineStep(id="brut", **ocr),
    PipelineStep(id="prep", kind="preprocess", adapter_name="preprocess:deskew",
                 input_types=(T.IMAGE,), output_types=(T.IMAGE,)),
    PipelineStep(id="redresse", inputs_from={T.IMAGE: "prep"}, **ocr)))
spec = RunSpec(corpus=CorpusSpec(name="ce", documents=docs), pipelines=(chaine,),
    evaluation=EvaluationSpec(views=(text_view("v_brut", target_step="brut"),
                                     text_view("v_redresse", target_step="redresse"))),
    adapter_kwargs={"tesseract:fra": {"label": "fra", "lang": "fra", "psm": 6},
                    "preprocess:deskew": {"label": "deskew", "operations": "deskew", "skew_amplitude_deg": 12.0}},
    run_id=os.environ.get("RUN_ID", "r"))
reg = ModuleRegistry(); register_default_modules(reg)
store = None if cache == "-" else ResumeStore(Path(cache))
res = run(spec, registry=reg, code_version="ce", resume_store=store, mode=mode, max_workers=workers)
data = json.loads(res.model_dump_json())
out = {}
for v in ("v_brut", "v_redresse"):
    from tests.adversarial.applicabilite_echecs._kit import per_document
    out[v] = {d.id: per_document(res, "ablation_deskew", d.id, view=v).value for d in docs}
out["steps"] = {u["document_id"]: [(s["step_id"], s["outcome"], s["reread"], s["produced_in"]) for s in u["steps"]] for u in data["usage"]}
print(json.dumps(out, sort_keys=True))
