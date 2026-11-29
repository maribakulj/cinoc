"""Nouveau ? Spec écrite à la main : mistral_ocr layout=true, étape qui ne déclare que
raw_text -> l'appel est fait (facturé) puis l'étape échoue ; `--check` l'accepte-t-il ?"""
import json, os, tempfile
from pathlib import Path
import cinoc.adapters.ocr.mistral_ocr as mo
from cinoc.app import run
from cinoc.app.modules.registry import ModuleRegistry, register_default_modules
from cinoc.domain.artifacts import ArtifactType as T
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from tests.adversarial.applicabilite_echecs._kit import corpus, spec, text_view
CAS = json.loads(Path("tests/fixtures/cassettes/ocr/mistral_ocr_4.json").read_text())
os.environ["MISTRAL_API_KEY"] = "sk-test"
appels = []
def fake(**kw):
    appels.append(1); kw["meter"].record_page() if hasattr(kw.get("meter"), "record_page") else None
    return json.loads(json.dumps(CAS["responses"]["blocs"]))
mo._invoke_mistral_ocr = fake
tmp = Path(tempfile.mkdtemp())
p = PipelineSpec(name="m", initial_inputs=(T.IMAGE,), steps=(PipelineStep(id="ocr", kind="ocr", adapter_name="mistral_ocr:m", input_types=(T.IMAGE,), output_types=(T.RAW_TEXT,)),))
s = spec(corpus(tmp, {"d1": "x"}), [p], [text_view("v")]).model_copy(update={"adapter_kwargs": {"mistral_ocr:m": {"label": "m", "model": "mistral-ocr-latest", "layout": True}}})
from cinoc.app.modules.registry import check_spec_settings
reg = ModuleRegistry(); register_default_modules(reg)
try:
    check_spec_settings(s, reg) if check_spec_settings.__code__.co_argcount >= 2 else None; print("check_spec_settings : accepte")
except Exception as e: print("check_spec_settings :", type(e).__name__, str(e)[:120])
r = run(s, registry=reg, code_version="ce", max_workers=1)
print("appels Mistral :", len(appels), "| issue", r.usage[0].outcome, r.usage[0].reason)
