"""segmentation_only est porte par la seule etape du segmenteur. Une chaine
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
brique = Segmenteur(name="ce_seg_only", contenu=lambda _a: C.mise_en_page_json(seg), in_type=T.IMAGE, out_type=T.LAYOUT)
METS = ("region_cer", "region_detection", "reading_order_tau")
def run(steps, d):
    image = Path(d) / "d1.png"; image.write_bytes(b"\x89PNG stub")
    gt = Path(d) / "d1.gt.xml"; gt.write_bytes(VT)
    doc = DocumentRef(id="d1", image_uri=str(image), ground_truths=(GroundTruthRef(type=T.LAYOUT, uri=str(gt)),))
    spec = RunSpec(run_id="ce", corpus=CorpusSpec(name="ce", documents=(doc,)),
                   pipelines=(PipelineSpec(name="p", initial_inputs=(T.IMAGE,), steps=steps),),
                   adapter_kwargs={"reading_order:ordre": {"label": "ordre", "strategy": "topdown"}},
                   evaluation=EvaluationSpec(views=(EvaluationView(name="structure", candidate_types=frozenset({T.LAYOUT}), metric_names=METS),)))
    r = lancer(spec, [brique])
    (e,) = [x for x in r.documents if x.view == "structure"]
    return {s.metric: (s.applicability, s.value) for s in e.scores}
s1 = PipelineStep(id="seg", kind="segmentation", adapter_name="ce_seg_only", input_types=(T.IMAGE,), output_types=(T.LAYOUT,))
s2 = PipelineStep(id="ordre", kind="reading_order", adapter_name="reading_order:ordre", input_types=(T.LAYOUT,), output_types=(T.LAYOUT,), inputs_from={T.LAYOUT: "seg"})
with tempfile.TemporaryDirectory() as d:
    print("segmenteur seul           :", run((s1,), d))
with tempfile.TemporaryDirectory() as d:
    print("segmenteur -> reading_order:", run((s1, s2), d))
