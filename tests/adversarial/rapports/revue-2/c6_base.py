"""Point 6 (A11) : une étape de PROJECTION (layout_to_text : LAYOUT -> RAW_TEXT)
passe le filtre structurel « correcteur » de correction_readings (entrée dans
{RAW_TEXT, CORRECTED_TEXT, LAYOUT}, sortie texte) : la vue qui la note reçoit un
bilan de correction, alors qu'aucun correcteur n'a été exécuté."""
import json, tempfile
from pathlib import Path
from cinoc.domain.layout import CanonicalLayout, LayoutPage, Region, Line
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.app import run
from tests.adversarial.applicabilite_echecs._kit import corpus, spec, text_view
from tests.adversarial.applicabilite_echecs._kit import registry_with as registre; from cinoc.domain.artifacts import ArtifactType as T; from cinoc.domain.artifacts import Artifact, compute_content_hash; from cinoc.pipeline.types import StepOutput
lay = CanonicalLayout(pages=(LayoutPage(regions=(Region(id="r1", lines=(Line(id="l1", text="le chat noir"),)),), reading_order=("r1",)),))
class Seg:
    name="ce_seg"; version="1"; input_types=frozenset({T.IMAGE}); output_types=frozenset({T.LAYOUT})
    def execute(self, inputs, params, context, control):
        f=Path(context.workspace_uri)/"l.json"; b=lay.model_dump_json().encode(); f.write_bytes(b)
        return StepOutput(artifacts={T.LAYOUT: Artifact(id="d1:seg:layout", document_id=context.document_id, type=T.LAYOUT, uri=str(f), content_hash=compute_content_hash(b))})
seg=Seg()
tmp = Path(tempfile.mkdtemp()); c = corpus(tmp, {"d1": "le chat noir"})
p = PipelineSpec(name="seg_proj", initial_inputs=(T.IMAGE,), steps=(
    PipelineStep(id="seg", kind="segmentation", adapter_name="ce_seg", input_types=(T.IMAGE,), output_types=(T.LAYOUT,)),
    PipelineStep(id="texte", kind="projection", adapter_name="layout_to_text:proj", input_types=(T.LAYOUT,), output_types=(T.RAW_TEXT,)),
))
s = spec(c, [p], [text_view("v")], analyses="toutes").model_copy(update={"adapter_kwargs": {"layout_to_text:proj": {"label": "proj"}}})
r = run(s, registry=registre(seg), code_version="ce", max_workers=1)
print("issue", [(u.outcome, u.message) for u in r.usage])
kinds = [(a.view, a.payload.kind) for a in r.analyses]
print("analyses :", kinds)
for a in r.analyses:
    if a.payload.kind == "correction":
        print(json.dumps(json.loads(a.payload.model_dump_json()), ensure_ascii=False)[:700])
