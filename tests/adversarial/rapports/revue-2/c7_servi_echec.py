"""I7 : une étape DISTANTE qui a facturé puis échoué : son record dit served_models=()
(« moteur local, aucun modèle servi ») au lieu de None (« inconnu »)."""
import json, tempfile
from pathlib import Path
from cinoc.domain.usage import ResourceUsage
from tests.adversarial.applicabilite_echecs._kit import corpus, spec, text_view
from tests.adversarial.etape._etape import Brique, etape, pipeline, lancer, echoue
tmp = Path(tempfile.mkdtemp())
llm = Brique("ce_llm", echoue("refus", billed=ResourceUsage(tokens_in=10, tokens_out=3)), servi=lambda a: ("gpt-x-2026",))
r = lancer(spec(corpus(tmp, {"d1": "x"}), [pipeline("P", etape("s", llm))], [text_view("v")]), [llm], cache=tmp / "c")
l = r.usage[0].steps[0]
print("issue", l.outcome, "| facture", l.usage.tokens_in, "| served_models", l.served_models)
