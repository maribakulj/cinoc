"""layout_text_level a trois valeurs, `inherited` remonte le long des records :
chaines longues, fan-out au milieu, reading_order dont l'entree est alto_source (la VT),
reprise/rescore. Base : seg_puis_ordre.py."""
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
brique = Segmenteur(name="ce_seg", contenu=lambda _a: C.mise_en_page_json(seg), in_type=T.IMAGE, out_type=T.LAYOUT)
TEXTES = {"a": "un deux", "b": "trois"}
reco = C.Brique("ce_reco", lambda appel: TEXTES[appel.entrees[T.IMAGE].region_id or ""], in_type=T.IMAGE, out_type=T.RAW_TEXT)
KW = {f"reading_order:o{k}": {"label": f"o{k}", "strategy": "topdown"} for k in range(4)}
def ordre(k, src):
    return PipelineStep(id=f"o{k}", kind="reading_order", adapter_name=f"reading_order:o{k}", input_types=(T.LAYOUT,), output_types=(T.LAYOUT,), inputs_from={T.LAYOUT: src})
SEG = PipelineStep(id="seg", kind="segmentation", adapter_name="ce_seg", input_types=(T.IMAGE,), output_types=(T.LAYOUT,))
FAN = PipelineStep(id="fan", kind="recognition", adapter_name="ce_reco", input_types=(T.LAYOUT, T.IMAGE), output_types=(T.LAYOUT,), inputs_from={T.LAYOUT: "o0"}, fanout=True)
def run(steps, d, cache=None, mode=None, alto_voisin=False):
    image = Path(d) / "d1.png"; image.write_bytes(b"\x89PNG stub")
    gt = Path(d) / ("d1.xml" if alto_voisin else "d1.gt.xml"); gt.write_bytes(VT)
    doc = DocumentRef(id="d1", image_uri=str(image), ground_truths=(GroundTruthRef(type=T.LAYOUT, uri=str(gt)),))
    spec = RunSpec(run_id="ce", corpus=CorpusSpec(name="ce", documents=(doc,)),
                   pipelines=(PipelineSpec(name="p", initial_inputs=(T.IMAGE,), steps=steps),), adapter_kwargs=KW,
                   evaluation=EvaluationSpec(views=(EvaluationView(name="structure", candidate_types=frozenset({T.LAYOUT}), metric_names=("region_cer", "region_detection")),)))
    r = lancer(spec, [brique, reco], cache=cache, mode=mode)
    (e,) = [x for x in r.documents if x.view == "structure"]
    lv = [(l.step_id, l.layout_text_level) for u in r.usage for l in u.steps]
    return {s.metric: (s.applicability, s.value) for s in e.scores}["region_cer"], lv
cas = {
    "seg -> o0 -> o1 -> o2 (absent attendu)": (SEG, ordre(0, "seg"), ordre(1, "o0"), ordre(2, "o1")),
    "seg -> o0 -> fan -> o1 (present attendu)": (SEG, ordre(0, "seg"), FAN, ordre(1, "fan")),
}
for nom, steps in cas.items():
    with tempfile.TemporaryDirectory() as d:
        print(nom, ":", run(steps, d))
SRC = C.etape_source()
with tempfile.TemporaryDirectory() as d:
    print("alto_source(VT) -> o0 (present attendu) :", run((SRC, ordre(0, "source")), d, alto_voisin=True))
with tempfile.TemporaryDirectory() as d:
    cache = Path(d) / "cache"
    for mode in ("fresh", "resume", "rescore"):
        print(f"{mode:7s} seg -> o0 -> o1 :", run((SEG, ordre(0, "seg"), ordre(1, "o0")), d, cache, mode)[0])
