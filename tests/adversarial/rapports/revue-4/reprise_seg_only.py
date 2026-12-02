"""Reprise : segmentation_only dans la definition calculee (resume refuse un record
produit sous une autre declaration ; rescore relit la declaration enregistree).
(base : seg_puis_ordre.py) segmentation_only est porte par la seule etape du segmenteur. Une chaine
« segmenteur declare -> reading_order » (role du composeur, recipes.py) notee a
l'etape reading_order : region_cer devient applicable et compte toute la VT
perdue, alors que la sortie est la meme mise en page sans texte. Temoin : le
segmenteur seul (N/A)."""
import tempfile
from pathlib import Path
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.layout import CanonicalLayout, LayoutPage
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.correspondance import _correspondance as C
from tests.adversarial.etape._etape import lancer
VT = C.alto([("r1", (0, 0, 100, 40), "un deux"), ("r2", (0, 50, 100, 90), "trois")])
seg = CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=(C.region("a", (0, 0, 100, 40)), C.region("b", (0, 50, 100, 90))), reading_order=("a", "b")),))
class Segmenteur(C.Brique):
    layout_text_level = "absent"
def _c(_a):
    appels.append(1); return C.mise_en_page_json(seg)
brique = Segmenteur(name="ce_seg_only", contenu=_c, in_type=T.IMAGE, out_type=T.LAYOUT)
METS = ("region_cer", "region_detection", "reading_order_tau")
appels = []
def run(steps, d, cache=None, mode=None):
    image = Path(d) / "d1.png"; image.write_bytes(b"\x89PNG stub")
    gt = Path(d) / "d1.gt.xml"; gt.write_bytes(VT)
    doc = DocumentRef(id="d1", image_uri=str(image), ground_truths=(GroundTruthRef(type=T.LAYOUT, uri=str(gt)),))
    spec = RunSpec(run_id="ce", corpus=CorpusSpec(name="ce", documents=(doc,)),
                   pipelines=(PipelineSpec(name="p", initial_inputs=(T.IMAGE,), steps=steps),),
                   adapter_kwargs={"reading_order:ordre": {"label": "ordre", "strategy": "topdown"}},
                   evaluation=EvaluationSpec(views=(EvaluationView(name="structure", candidate_types=frozenset({T.LAYOUT}), metric_names=METS),)))
    r = lancer(spec, [brique], cache=cache, mode=mode)
    (e,) = [x for x in r.documents if x.view == "structure"]
    return {s.metric: (s.applicability, s.value) for s in e.scores}
s1 = PipelineStep(id="seg", kind="segmentation", adapter_name="ce_seg_only", input_types=(T.IMAGE,), output_types=(T.LAYOUT,))
with tempfile.TemporaryDirectory() as d:
    cache = Path(d) / "cache"
    for mode, decl in (("fresh", True), ("resume", False), ("resume", True), ("rescore", False)):
        Segmenteur.layout_text_level = "absent" if decl else "present"
        n = len(appels)
        print(f"{mode:8s} declare={decl!s:5s} execute={len(appels) - n if False else ''}", run((s1,), d, cache, mode)["region_cer"], "appels", len(appels) - n)
