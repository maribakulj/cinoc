"""I7 : une brique tierce DISTANTE écrite selon docs/PLUGINS.md (qui ne nomme pas
StepOutput.served_models) facture des jetons. En échec, Cinoc publie « inconnu »
(None, D8 : facturé → None) ; en succès, il publie () = « moteur local, aucun modèle
servi ». Même appel distant, deux provenances contraires."""
import tempfile
from pathlib import Path
from cinoc.domain.usage import ResourceUsage
from tests.adversarial.etape._etape import Brique, etape, pipeline, lancer, texte, echoue
from tests.adversarial.applicabilite_echecs._kit import T
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.run_spec import RunSpec

facture = ResourceUsage(tokens_in=1200, tokens_out=300)
def run(brique):
    tmp = Path(tempfile.mkdtemp()); (tmp / "d1.png").write_bytes(b"\x89PNG"); (tmp / "d1.gt.txt").write_text("bonjour")
    spec = RunSpec(run_id="i7", corpus=CorpusSpec(name="c", documents=(DocumentRef(id="d1", image_uri=str(tmp / "d1.png"), ground_truths=(GroundTruthRef(type=T.RAW_TEXT, uri=str(tmp / "d1.gt.txt")),)),)),
                   pipelines=(pipeline("p", etape("lecture", brique)),),
                   evaluation=EvaluationSpec(views=(EvaluationView(name="v", candidate_types=frozenset({T.RAW_TEXT}), metric_names=("cer",)),)))
    r = lancer(spec, [brique])
    for u in r.usage:
        for s in u.steps:
            print(f"  {brique.name}: issue={s.outcome} served_models={s.served_models!r}")
print("succès, facturé :"); run(Brique(name="vlm_distant_ok", contenu=texte("bonjour"), usage=facture))
print("échec, facturé :");  run(Brique(name="vlm_distant_ko", contenu=echoue(billed=facture)))
