"""cli_layout / ocrd sans le reglage layout_text_level : refus AVANT tout appel ?
La commande cli ecrit un temoin ; s'il existe apres le refus, l'outil a tourne."""
import tempfile
from pathlib import Path
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.correspondance import _correspondance as C
from tests.adversarial.etape._etape import lancer
for kind, kw in (("cli_layout", {"label": "x", "command": "touch {temoin}"}), ("ocrd", {"label": "x", "processor": "ocrd-tesserocr-segment"})):
    for niveau in (None, "absent", "bogus"):
        with tempfile.TemporaryDirectory() as d:
            temoin = Path(d) / "TEMOIN"
            image = Path(d) / "d1.png"; image.write_bytes(b"\x89PNG stub")
            gt = Path(d) / "d1.gt.xml"; gt.write_bytes(C.alto([("r1", (0, 0, 10, 10), "a")]))
            doc = DocumentRef(id="d1", image_uri=str(image), ground_truths=(GroundTruthRef(type=T.LAYOUT, uri=str(gt)),))
            k = dict(kw); k = {a: (b.format(temoin=temoin) if isinstance(b, str) else b) for a, b in k.items()}
            if niveau: k["layout_text_level"] = niveau
            spec = RunSpec(run_id="ce", corpus=CorpusSpec(name="ce", documents=(doc,)),
                pipelines=(PipelineSpec(name="p", initial_inputs=(T.IMAGE,), steps=(PipelineStep(id="s", kind="segmentation", adapter_name=f"{kind}:x", input_types=(T.IMAGE,), output_types=(T.LAYOUT,)),)),),
                adapter_kwargs={f"{kind}:x": k},
                evaluation=EvaluationSpec(views=(EvaluationView(name="structure", candidate_types=frozenset({T.LAYOUT}), metric_names=("region_cer",)),)))
            try:
                r = lancer(spec, []); out = "run termine : " + str([u.outcome for u in r.usage])
            except Exception as e:
                out = f"refus {type(e).__name__}: {str(e).splitlines()[0][:110]}"
            print(f"{kind:10s} reglage={niveau!s:7s} temoin_cree={temoin.exists()!s:5s} {out}")
