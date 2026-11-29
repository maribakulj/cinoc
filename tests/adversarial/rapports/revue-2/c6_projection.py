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
from tests.adversarial.etape._etape import Brique, registre, T
lay = CanonicalLayout(pages=(LayoutPage(regions=(Region(id="r1", lines=(Line(id="l1", text="le chat noir"),)),), reading_order=("r1",)),))
seg = Brique("ce_seg", lambda a: lay.model_dump_json(), out_type=T.LAYOUT)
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
