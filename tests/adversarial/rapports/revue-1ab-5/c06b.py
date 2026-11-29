"""C06 — Qualité opérationnelle et recalcul des agrégats depuis le JSON v6.

Corpus 4 pages, vue texte projetée depuis une mise en page (layout_to_text).
  A : d1 exact ; d2 sortie **illisible** (JSON de layout invalide) ; d3 échec moteur ;
      d4 partielle déclarée (moitié du texte).
  B : d1 exact ; d2 mise en page **vide** (rien de lu) ; d3 exact ; d4 tronquée.
Attendu (§ 2.1 f) : l'opérationnel = toutes les unités attendues ; un échec ou une
sortie inexploitable notée comme une sortie vide. On vérifie aussi que chaque agrégat
publié se recalcule à partir des observations conservées dans le JSON (rév. 7, I)."""
import sys, tempfile, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from _brique import RawBrick
from cinoc.adapters.extension import AdapterStepError, ArtifactType as T
from cinoc.domain.layout import CanonicalLayout, LayoutPage, Region, Line
from cinoc.domain.projection import ProjectionSpec
from cinoc.domain.evaluation import EvaluationView
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.statistics import combine, edit_rate
from tests.adversarial.applicabilite_echecs._kit import (corpus, registry_with, step,
    pipeline, spec, execute)

def lay(text):
    lines = tuple(Line(text=t) for t in text.split("\n")) if text else ()
    return CanonicalLayout(pages=(LayoutPage(regions=(Region(id="r1", lines=lines),) if lines else ()),)).model_dump_json().encode()

REF = {"d1": "abcdefghij", "d2": "klmnopqrst", "d3": "uvwxyz0123", "d4": "ABCDEFGHIJ"}
policy = sys.argv[1] if len(sys.argv) > 1 else "exclude"
with tempfile.TemporaryDirectory() as t:
    c = corpus(Path(t), REF)
    a = RawBrick("brick_a", {"d1": lay(REF["d1"]), "d2": b'{"pages": [ oops', "d3": AdapterStepError("panne"),
                             "d4": lay("ABCDE")}, partial=frozenset({"d4"}), out_type=T.LAYOUT)
    b = RawBrick("brick_b", {"d1": lay(REF["d1"]), "d2": lay(""), "d3": lay(REF["d3"]), "d4": lay("ABCDEFG")},
                 truncate=frozenset({"d4"}), out_type=T.LAYOUT)
    view = EvaluationView(name="texte", candidate_types=frozenset({T.LAYOUT}), metric_names=("cer",),
        projection=ProjectionSpec(source_type=T.LAYOUT, target_type=T.RAW_TEXT, projector_name="layout_to_text"))
    s = spec(c, [pipeline("A", step("ocr", "brick_a", out_type=T.LAYOUT)),
                 pipeline("B", step("ocr", "brick_b", out_type=T.LAYOUT))], [view], failure_policy=policy)
    r = execute(s, registry_with(a, b))
raw = r.model_dump_json()
open(sys.argv[2], "w").write(raw)
