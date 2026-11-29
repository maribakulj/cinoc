"""Point 3 : la clé aval lit le content_hash DÉCLARÉ par le module amont pendant
le run, mais le digest du blob quand l'amont est relu. Si les deux diffèrent
(ex. Windows : Path.write_text traduit \n en \r\n, alors que tesseract/kraken/LLM
déclarent sha256(text)), l'aval est repayé en `resume` et l'archive n'est pas
relisible en `rescore`. Émulé ici en forçant newline="\r\n" dans write_text."""
import pathlib, tempfile, os
from pathlib import Path
_orig = pathlib.Path.write_text
def windows_write_text(self, data, encoding=None, errors=None, newline=None):
    return _orig(self, data, encoding=encoding, errors=errors, newline="\r\n")
pathlib.Path.write_text = windows_write_text
from PIL import Image, ImageDraw, ImageFont
from cinoc.app import run
from cinoc.app.resume import ResumeStore
from cinoc.domain.artifacts import ArtifactType as T
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec
from tests.adversarial.applicabilite_echecs._kit import text_view
from tests.adversarial.etape._etape import Brique, registre
tmp = Path(tempfile.mkdtemp())
page = Image.new("L", (1000, 300), 255); d = ImageDraw.Draw(page); f = ImageFont.load_default(size=44)
d.text((30, 40), "Le Petit Journal", fill=0, font=f); d.text((30, 160), "douze mars 1894", fill=0, font=f); page.save(tmp / "p.png")
(tmp / "p.gt.txt").write_bytes(b"Le Petit Journal\ndouze mars 1894")
c = CorpusSpec(name="c", documents=(DocumentRef(id="p", image_uri=str(tmp / "p.png"), ground_truths=(GroundTruthRef(type=T.RAW_TEXT, uri=str(tmp / "p.gt.txt")),)),))
corr = Brique("ce_corr", lambda a: a.entree(T.RAW_TEXT).decode().upper(), in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT)
p = PipelineSpec(name="P", initial_inputs=(T.IMAGE,), steps=(
    PipelineStep(id="ocr", kind="ocr", adapter_name="tesseract:fra", input_types=(T.IMAGE,), output_types=(T.RAW_TEXT,)),
    PipelineStep(id="corr", kind="correction", adapter_name="ce_corr", input_types=(T.RAW_TEXT,), output_types=(T.CORRECTED_TEXT,))))
s = RunSpec(corpus=c, pipelines=(p,), evaluation=EvaluationSpec(views=(text_view("v", candidates=(T.CORRECTED_TEXT,)),)), adapter_kwargs={"tesseract:fra": {"label": "fra", "lang": "fra", "psm": 6}})
cache = tmp / "cache"
run(s, registry=registre(corr), code_version="ce", resume_store=ResumeStore(cache), mode="resume", max_workers=1)
n1 = len(corr.appels)
r2 = run(s, registry=registre(corr), code_version="ce", resume_store=ResumeStore(cache), mode="resume", max_workers=1)
print("appels du correcteur : run 1 =", n1, "; reprise =", len(corr.appels) - n1, "(attendu 0) ; lignes :", [(l.step_id, l.reread) for l in r2.usage[0].steps])
try:
    s2 = s
    tmp2 = tmp / "c2"
    # archive d'un seul run, relue
    cache2 = tmp / "cache2"
    run(s, registry=registre(corr), code_version="ce", resume_store=ResumeStore(cache2), mode="fresh", max_workers=1)
    run(s, registry=registre(Brique("ce_corr", lambda a: 1/0, in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT)), code_version="ce", resume_store=ResumeStore(cache2), mode="rescore", max_workers=1)
    print("rescore : OK")
except Exception as e:
    print("rescore de l'archive d'un run complet :", type(e).__name__, str(e)[:120])
