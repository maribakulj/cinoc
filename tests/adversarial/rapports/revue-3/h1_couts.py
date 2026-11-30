import json, tempfile
from pathlib import Path
from tests.adversarial.identite._identite import monter_campagne, lancer, SORTIES_1, SORTIES_2, Brique
from tests.adversarial.etape._etape import par_document
from cinoc.domain.usage import ResourceUsage
from cinoc.app.archive import Archive
from cinoc.domain.run_spec import RunSpec
base = Path(tempfile.mkdtemp(prefix="h1-"))
u = ResourceUsage(tokens_in=1000, tokens_out=500, duration_seconds=2.0)
camp = monter_campagne(base / "c", usage=u)
spec = camp.spec.model_copy(update={"evaluation": camp.spec.evaluation.model_copy(update={"analyses": ("economics",)})}) if "analyses" in type(camp.spec.evaluation).model_fields else camp.spec
print("analyses field:", "analyses" in type(camp.spec.evaluation).model_fields)
br = [Brique("ce_moteur_1", par_document(SORTIES_1), usage=u), Brique("ce_moteur_2", par_document(SORTIES_2), usage=u)]
r0 = lancer(spec, br, cache=base / "c2")
r1 = lancer(spec, br, cache=base / "c2", mode="resume")
def eco(r):
    for a in r.analyses:
        if a.payload.kind == "economics":
            p = json.loads(a.payload.model_dump_json())
            return {"not_computed": p.get("not_computed"), "rows": [(x["pipeline"], x.get("cost_eur"), x.get("tokens_in"), x.get("n_resumed"), [(h["produced_in"], h["tokens_in"], h["cost_eur"]) for h in x.get("historical", [])]) for x in p["pipelines"]], "pareto": p.get("pareto_cost"), "marginal": p.get("marginal")}
print("fresh :", eco(r0)); print("resume:", eco(r1))
print("usage lignes resume:", [(l.pipeline, l.document_id, l.usage.tokens_in, [(h.produced_in, h.usage.tokens_in) for h in l.historical_usage]) for l in r1.usage])
