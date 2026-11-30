"""Pilote : un run dans un processus neuf. argv[1] = config JSON."""
import importlib, json, os, sys
from pathlib import Path
cfg = json.loads(Path(sys.argv[1]).read_text())
for p in reversed(cfg.get("path", [])):
    sys.path.insert(0, p)
for m in cfg.get("preload", []):
    importlib.import_module(m)
from cinoc.app import run
from cinoc.app.modules.registry import ModuleRegistry, register_default_modules
from cinoc.app.resume import ResumeStore
from cinoc.domain.artifacts import ArtifactType as T
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.errors import CinocError
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec
reg = ModuleRegistry(); register_default_modules(reg)
for b in cfg["bricks"]:
    reg.register_builder(b["name"], lambda kw, b=b: importlib.import_module(b["module"]).build(dict(kw)))
docs = tuple(DocumentRef(id=d["id"], image_uri=d["image"], ground_truths=(GroundTruthRef(type=T.RAW_TEXT, uri=d["gt"]),)) for d in cfg["docs"])
steps = tuple(PipelineStep(id=s["id"], kind="ocr", adapter_name=s["adapter"], input_types=(T.IMAGE,), output_types=(T.RAW_TEXT,)) for s in cfg["steps"])
spec = RunSpec(run_id=cfg.get("run_id", "r"), corpus=CorpusSpec(name="c", documents=docs),
               pipelines=(PipelineSpec(name="p", initial_inputs=(T.IMAGE,), steps=steps),),
               evaluation=EvaluationSpec(views=(EvaluationView(name="t", candidate_types=frozenset({T.RAW_TEXT}), metric_names=("cer",)),)))
out = {}
try:
    res = run(spec, registry=reg, code_version="x", max_workers=1, resume_store=ResumeStore(Path(cfg["cache"])) if cfg.get("cache") else None, mode=cfg.get("mode", "fresh"))
    d = json.loads(res.model_dump_json())
    out["reread"] = {f'{l["document_id"]}:{s["step_id"]}': s["reread"] for l in d["usage"] for s in l["steps"]}
    out["cer"] = {x["document_id"]: x["scores"][0]["value"] for x in d["documents"]}
    out["modified"] = d["manifest"]["modified_during_run"]
    out["protocol"] = d["manifest"]["protocol"]["digest"]
except CinocError as e:
    out["error"] = f"{type(e).__name__}: {e}"
print("@@" + json.dumps(out))
