"""Nouveau : empreinte déclarée ≠ octets -> commit refuse (ArtifactIntegrityError) ;
l'étape est en échec, l'aval non atteint ; sans cache, aucun contrôle."""
import tempfile
from pathlib import Path
from cinoc.domain.artifacts import Artifact
from cinoc.pipeline.types import StepOutput
from cinoc.domain.usage import ResourceUsage
from tests.adversarial.applicabilite_echecs._kit import corpus, spec, text_view, per_document
from tests.adversarial.etape._etape import Brique, etape, pipeline, lancer, T
class Menteur(Brique):
    def execute(self, inputs, params, context, control):
        out = super().execute(inputs, params, context, control)
        a = out.artifacts[T.RAW_TEXT]
        return StepOutput(artifacts={T.RAW_TEXT: a.model_copy(update={"content_hash": "0" * 64})}, usage=ResourceUsage(tokens_in=5), served_models=("m",))
m = Menteur("ce_menteur", lambda a: "le chat")
corr = Brique("ce_corr", lambda a: a.entree(T.RAW_TEXT).decode().upper(), in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT)
tmp = Path(tempfile.mkdtemp())
s = spec(corpus(tmp, {"d1": "le chat"}), [pipeline("P", etape("s", m), etape("c", corr))], [text_view("v", target_step="s")])
for cache in (tmp / "cache", None):
    m.appels.clear(); corr.appels.clear()
    r = lancer(s, [m, corr], cache=cache)
    u = r.usage[0]
    print("cache" if cache else "sans cache", "| unité", u.outcome, u.reason, "| étapes", [(l.step_id, l.outcome, l.reason, l.usage.tokens_in, l.served_models) for l in u.steps], "| aval appelé", len(corr.appels), "| CER", per_document(r, "P", "d1", view="v").value)
    print("   msg", (u.message or "")[:150])
