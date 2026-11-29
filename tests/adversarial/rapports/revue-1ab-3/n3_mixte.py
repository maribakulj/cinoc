"""N3 — variantes : (a) sidecar mixte (une ligne déclarée, une non) dans une unité ;
(b) pipeline mixte : d1 déclare (sidecar à line_class + line_outcomes de l'étape),
d2 à l'ancienne forme (sans line_class, sans line_outcomes). Avec et sans l'analyse
des décisions : que publient DecisionsPayload, PipelineResult.line_outcomes, usage,
et le rapport ?"""
import dataclasses, json, re, tempfile
from pathlib import Path
from cinoc.domain.usage import LineOutcomes
from tests.adversarial.applicabilite_echecs._kit import T, corpus, execute, pipeline, registry_with, spec, text_view
from tests.adversarial.applicabilite_echecs._kit_revue import BriqueArchiveSansClasses, LIGNES_SANS_CLASSE, texte_visible
from cinoc.domain.pipeline import PipelineStep
from cinoc.reports.renderer import default_report_renderer
DECL = [dict(LIGNES_SANS_CLASSE[0], line_class="corrected", class_code=None),
        dict(LIGNES_SANS_CLASSE[1], line_class="abstained", class_code=None)]
@dataclasses.dataclass
class Mixte(BriqueArchiveSansClasses):
    par_doc: dict = dataclasses.field(default_factory=dict)
    declare: dict = dataclasses.field(default_factory=dict)
    def execute(self, inputs, params, context, control):
        self.lignes = self.par_doc[context.document_id]
        out = super().execute(inputs, params, context, control)
        lo = self.declare.get(context.document_id)
        return dataclasses.replace(out, line_outcomes=lo) if lo else out
def run(tmp, par_doc, declare, analyses):
    b = Mixte("ce_mixte", "le soleil luit", (), par_doc=par_doc, declare=declare)
    ch = pipeline("mixte", PipelineStep(id="corr", kind="correction", adapter_name="ce_mixte", input_types=(T.IMAGE,), output_types=(T.CORRECTED_TEXT, T.DECISIONS)))
    return execute(spec(corpus(tmp, {"d1": "le soleil luit", "d2": "le soleil luit"}), [ch], [text_view(candidates=(T.CORRECTED_TEXT,))], analyses=analyses), registry_with(b))
def show(tag, r):
    d = json.loads(r.model_dump_json())
    dec = [p for a in d["analyses"] if a["payload"]["kind"] == "decisions" for p in a["payload"]["pipelines"]]
    print(f"== {tag}\n  decisions payload: {[(p.get('status'), p['n_lines'], p['corrected'], p['abstained'], p['fallback']) for p in dec]}")
    print(f"  PipelineResult.line_outcomes: {[p['line_outcomes'] for p in d['pipelines']]}")
    print(f"  usage.line_outcomes: {[(u['document_id'], u['outcome'], u.get('line_outcomes')) for u in d['usage']]}")
    for lang in ("fr",):
        t = texte_visible(default_report_renderer().render(r, lang=lang))
        i = t.find("Décisions du correcteur")
        m = re.search(r"Pipeline Lignes Corrigées.{0,200}", t)
        print("  rapport:", m.group(0) if m else ("(pas de section)" if i < 0 else t[i:i+200]))
with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    mix_unit = [DECL[0], LIGNES_SANS_CLASSE[2]]
    (t/"a").mkdir(); show("(a) sidecar mixte d1, d2 déclaré, analyse decisions", run(t/"a", {"d1": mix_unit, "d2": DECL}, {}, ["decisions"]))
    lo = LineOutcomes(corrected=1, abstained=1)
    (t/"b").mkdir(); show("(b) pipeline mixte, analyse decisions", run(t/"b", {"d1": DECL, "d2": list(LIGNES_SANS_CLASSE)}, {"d1": lo}, ["decisions"]))
    (t/"c").mkdir(); show("(c) pipeline mixte, analyses par défaut (sans decisions)", run(t/"c", {"d1": DECL, "d2": list(LIGNES_SANS_CLASSE)}, {"d1": lo}, None))
