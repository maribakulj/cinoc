"""precomputed_layout « rejoue une mise en page pre-calculee (regions seules) »
(sa docstring) mais ne declare pas segmentation_only : noter le segmenteur
pre-calcule seul donne region_cer = 1,0 (toute la VT « perdue ») au lieu de
non applicable, comme pp_doclayout / doclayout_yolo / remote."""
import tempfile
from pathlib import Path
from cinoc.adapters.layout.precomputed import PrecomputedLayoutSource
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.layout import CanonicalLayout, LayoutPage
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.correspondance import _correspondance as C
from tests.adversarial.etape._etape import lancer
print("PrecomputedLayoutSource.layout_text_level =", getattr(PrecomputedLayoutSource, "layout_text_level", "non declare"))
VT = C.alto([("r1", (0, 0, 100, 40), "un deux"), ("r2", (0, 50, 100, 90), "trois")])
seg = CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=(C.region("a", (0, 0, 100, 40)), C.region("b", (0, 50, 100, 90))), reading_order=("a", "b")),))
with tempfile.TemporaryDirectory() as d:
    image = Path(d) / "d1.png"; image.write_bytes(b"\x89PNG stub")
    (Path(d) / "d1.layout.json").write_text(seg.model_dump_json())
    gt = Path(d) / "d1.gt.xml"; gt.write_bytes(VT)
    doc = DocumentRef(id="d1", image_uri=str(image), ground_truths=(GroundTruthRef(type=T.LAYOUT, uri=str(gt)),))
    spec = RunSpec(run_id="ce", corpus=CorpusSpec(name="ce", documents=(doc,)),
        pipelines=(PipelineSpec(name="p", initial_inputs=(T.IMAGE,), steps=(PipelineStep(id="seg", kind="segmentation", adapter_name="precomputed_layout", input_types=(T.IMAGE,), output_types=(T.LAYOUT,)),)),),
        evaluation=EvaluationSpec(views=(EvaluationView(name="structure", candidate_types=frozenset({T.LAYOUT}), metric_names=("region_cer", "region_detection")),)))
    r = lancer(spec, [])
    (e,) = [x for x in r.documents if x.view == "structure"]
    print({s.metric: (s.applicability, s.value) for s in e.scores})
