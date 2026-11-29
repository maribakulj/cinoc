"""B2 à la tête : Mistral OCR via le planificateur de recette, layout off/on ×
réponse markdown/blocs ; puis rapport + résumé CLI."""
import json, os, tempfile
from pathlib import Path
import cinoc.adapters.ocr.mistral_ocr as mo
from cinoc.app import run
from cinoc.app.modules.registry import ModuleRegistry, register_default_modules
from cinoc.app.recipes import plan_from_recipe, recipe_by_name
from cinoc.domain.artifacts import ArtifactType as T
from cinoc.domain.evaluation import EvaluationSpec
from cinoc.domain.run_spec import RunSpec
from cinoc.reports.renderer import default_report_renderer
import cinoc.interfaces._run_summary as rs
from tests.adversarial.applicabilite_echecs._kit import corpus, text_view, per_document
CAS = json.loads(Path("tests/fixtures/cassettes/ocr/mistral_ocr_4.json").read_text())
os.environ["MISTRAL_API_KEY"] = "sk-test"
for layout in (False, True):
    for scen in ("markdown", "blocs"):
        mo._invoke_mistral_ocr = lambda scen=scen, **_: json.loads(json.dumps(CAS["responses"][scen]))
        tmp = Path(tempfile.mkdtemp()); c = corpus(tmp, {"d1": CAS["ground_truth"]})
        p, kw = plan_from_recipe(recipe_by_name("ocr_simple"), choices={"ocr": "mistral_ocr"}, params={"ocr": {"model": "mistral-ocr-latest", "layout": layout}})
        p = p.model_copy(update={"steps": p.steps[:1]})
        s = RunSpec(corpus=c, pipelines=(p,), evaluation=EvaluationSpec(views=(text_view("v"),)), adapter_kwargs=kw)
        reg = ModuleRegistry(); register_default_modules(reg)
        r = run(s, registry=reg, code_version="ce", max_workers=1)
        u = r.usage[0]; sc = per_document(r, p.name, "d1", view="v")
        try: default_report_renderer().render(r, lang="fr"); rep = "ok"
        except Exception as e: rep = f"{type(e).__name__} {e}"
        print(f"layout={layout} {scen:8s} déclaré={[t.value for t in p.steps[0].output_types]} issue={u.outcome} motif={u.reason} CER={sc.value} validité={getattr(sc,'validity',None)} rapport={rep} msg={(u.message or '')[:90]!r}")
