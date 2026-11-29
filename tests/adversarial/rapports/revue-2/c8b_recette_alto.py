"""Point 8 (65fa623) : la recette `ocr_simple` avec `ocr = tesseract`, `alto=true`
(réglage déclaré de la brique, OUTPUTS_BY_SETTING absent à 65fa623) : l'étape
déclare RAW_TEXT (rôle), Tesseract produit ALTO_XML -> undeclared_output_type ?"""
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from cinoc.app import run
from cinoc.app.modules.registry import ModuleRegistry, register_default_modules
from cinoc.app.recipes import plan_from_recipe, recipe_by_name
from cinoc.domain.run_spec import RunSpec
from cinoc.domain.evaluation import EvaluationSpec
from tests.adversarial.applicabilite_echecs._kit import text_view, per_document
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.artifacts import ArtifactType as T
tmp = Path(tempfile.mkdtemp())
page = Image.new("L", (900, 200), 255); ImageDraw.Draw(page).text((30, 60), "Le Petit Journal", fill=0, font=ImageFont.load_default(size=44)); page.save(tmp / "p.png")
(tmp / "p.gt.txt").write_text("Le Petit Journal")
c = CorpusSpec(name="c", documents=(DocumentRef(id="p", image_uri=str(tmp / "p.png"), ground_truths=(GroundTruthRef(type=T.RAW_TEXT, uri=str(tmp / "p.gt.txt")),)),))
for alto in (False, True):
    p, kw = plan_from_recipe(recipe_by_name("ocr_simple"), choices={"ocr": "tesseract"}, params={"ocr": {"lang": "fra", "alto": alto}})
    p = p.model_copy(update={"steps": p.steps[:1]})
    s = RunSpec(corpus=c, pipelines=(p,), evaluation=EvaluationSpec(views=(text_view("v"),)), adapter_kwargs=kw)
    reg = ModuleRegistry(); register_default_modules(reg)
    r = run(s, registry=reg, code_version="ce", max_workers=1)
    u = r.usage[0]
    print(f"alto={alto} déclaré={[t.value for t in p.steps[0].output_types]} issue={u.outcome} motif={u.reason} msg={(u.message or '')[:110]!r}")
# Le rapport et le résumé CLI d'un run dont une unité est `undeclared_output_type`
from cinoc.reports.renderer import default_report_renderer
try:
    html = default_report_renderer().render(r, lang="fr") if hasattr(default_report_renderer(), "render") else None
    print("rapport : rendu", len(html or ""))
except Exception as e:
    print("rapport :", type(e).__name__, e)
import cinoc.interfaces._run_summary as rs
fn = [getattr(rs, n) for n in dir(rs) if callable(getattr(rs, n)) and not n.startswith("_") and n not in ("Counter",)]
print("fonctions _run_summary :", [f.__name__ for f in fn][:8])
try:
    print("unit_summary ->", rs.unit_summary([r]))
except Exception as e:
    print("unit_summary :", type(e).__name__, e)
import traceback
try:
    default_report_renderer().render(r, lang="fr")
except KeyError:
    tb = traceback.format_exc().strip().splitlines(); print("trace :", tb[-3].strip())
