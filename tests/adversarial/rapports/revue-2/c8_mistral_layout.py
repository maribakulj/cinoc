"""Point 8 : « produit ⊆ déclaré » et le LAYOUT que mistral_ocr publie « en plus »
quand la réponse porte des blocs (ce que la requête demande toujours, include_blocks).
L'étape d'une recette déclare RAW_TEXT (rôle ocr, _sorties) : elle échoue-t-elle ?"""
import json, tempfile
from pathlib import Path
import cinoc.adapters.ocr.mistral_ocr as mo
from cinoc.app import run
from cinoc.app.modules.registry import ModuleRegistry, register_default_modules
from cinoc.app.recipes import roles
from cinoc.domain.artifacts import ArtifactType as T
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from tests.adversarial.applicabilite_echecs._kit import corpus, spec, text_view, per_document
CAS = json.loads((Path("tests/fixtures/cassettes/ocr/mistral_ocr_4.json")).read_text())
import os; os.environ["MISTRAL_API_KEY"] = "sk-test"
for scen in ("markdown", "blocs"):
    mo._invoke_mistral_ocr = lambda scen=scen, **_: json.loads(json.dumps(CAS["responses"][scen]))
    tmp = Path(tempfile.mkdtemp())
    c = corpus(tmp, {"d1": CAS["ground_truth"]})
    sorties = tuple(roles()["ocr"].sorties) + ((T.LAYOUT,) if os.environ.get("AVEC_LAYOUT") else ())
    p = PipelineSpec(name="mistral", initial_inputs=(T.IMAGE,), steps=(PipelineStep(id="ocr", kind="ocr", adapter_name="mistral_ocr:m", input_types=(T.IMAGE,), output_types=sorties),))
    s = spec(c, [p], [text_view("v")]).model_copy(update={"adapter_kwargs": {"mistral_ocr:m": {"model": "mistral-ocr-latest", "label": "m"}}})
    reg = ModuleRegistry(); register_default_modules(reg)
    try:
        r = run(s, registry=reg, code_version="ce", max_workers=1)
    except Exception as e:
        print(scen, "EXC", type(e).__name__, str(e)[:300]); continue
    u = r.usage[0]
    print(f"[{scen}] déclaré={[t.value for t in sorties]} issue={u.outcome} motif={u.reason} msg={(u.message or '')[:140]!r} CER={per_document(r, 'mistral', 'd1', view='v').value}")
