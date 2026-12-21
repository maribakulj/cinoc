"""L'unité du caractère : point de code ou graphème (K6, D-453)."""

from __future__ import annotations

import html
import re
import unicodedata
from pathlib import Path

import pytest
from pydantic import ValidationError

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.diagnostics import DiagnosticsCollector
from cinoc.evaluation.metrics.text import cer, cer_diplomatic, char_accuracy
from cinoc.evaluation.protocol import ProtocolDefinition
from cinoc.evaluation.registry import MetricRegistry
from cinoc.formats.text import graphemes

_FRENCH = (
    "Le roi s'avança, très ému ; « Où est ma sœur ? » — Ça, Madame, ſçavoir.",
    "Le roy s’avança tres emu ; « Ou est ma soeur ? » - Ca, Madame, ſçavoir.",
)
_REPO = Path(__file__).resolve().parents[2]


def _ctx(ref: str, hyp: str, unit: str = "codepoint") -> DocContext:
    return DocContext(
        document_id="d", reference=ref, hypothesis=hyp, character_unit=unit  # type: ignore[arg-type]
    )


def test_french_nfc_cer_is_the_same_in_both_units() -> None:
    ref, hyp = (unicodedata.normalize("NFC", t) for t in _FRENCH)
    for metric in (cer, cer_diplomatic, char_accuracy):
        a = metric.fn(_ctx(ref, hyp, "codepoint"))
        b = metric.fn(_ctx(ref, hyp, "grapheme"))
        assert a.stat == b.stat
        assert a.value == b.value


def test_dropped_combining_mark_costs_one_edit_per_grapheme() -> None:
    ref, hyp = "vnuͤ ", "vnu "  # le « e » suscrit est omis
    code = cer.fn(_ctx(ref, hyp, "codepoint"))
    graph = cer.fn(_ctx(ref, hyp, "grapheme"))
    assert code.stat.deletions == 1 and code.stat.reference_length == 5
    # le graphème « uͤ » devient « u » : une substitution, sur 4 graphèmes
    assert (graph.stat.substitutions, graph.stat.deletions) == (1, 0)
    assert graph.stat.reference_length == 4
    # Un graphème entièrement omis coûte 1 aussi, quelle que soit sa taille.
    dropped = cer.fn(_ctx("auͤb", "ab", "grapheme"))
    assert dropped.stat.deletions == 1
    assert cer.fn(_ctx("auͤb", "ab", "codepoint")).stat.deletions == 2


def test_char_accuracy_follows_the_unit() -> None:
    obs = char_accuracy.fn(_ctx("auͤb", "ab", "grapheme"))
    assert obs.value == pytest.approx(2 / 3)


def test_confusions_follow_the_unit() -> None:
    for unit, expected in (("grapheme", ("uͤ", "u")), ("codepoint", None)):
        collector = DiagnosticsCollector(lines=False, character_unit=unit)  # type: ignore[arg-type]
        collector.observe("p", "d", "auͤb", "aub")
        pairs = collector._confusions["p"]
        if expected is None:
            assert not pairs  # un point de code omis : une suppression, pas de paire
        else:
            assert dict(pairs) == {expected: 1}


def test_view_default_is_grapheme_and_always_written() -> None:
    """A-C6 (D-455) : sans champ, la vue compte en graphèmes ; l'unité est toujours
    écrite, jamais omise, pour qu'aucun fichier sans elle ne se lise au défaut."""
    view = EvaluationView(name="v", candidate_types=frozenset({ArtifactType.RAW_TEXT}))
    assert view.character_unit == "grapheme"
    assert view.model_dump(mode="json")["character_unit"] == "grapheme"
    code = view.model_copy(update={"character_unit": "codepoint"})
    assert code.model_dump(mode="json")["character_unit"] == "codepoint"
    ctx = DocContext(document_id="d", reference="a", hypothesis="a")
    assert ctx.character_unit == "grapheme"


def test_a_new_spec_without_the_field_scores_in_graphemes() -> None:
    view = EvaluationView.model_validate(
        {"name": "v", "candidate_types": ["raw_text"], "metric_names": ["cer"]}
    )
    assert view.character_unit == "grapheme"
    explicit = EvaluationView.model_validate(
        {"name": "v", "candidate_types": ["raw_text"], "character_unit": "codepoint"}
    )
    assert explicit.character_unit == "codepoint"


def test_serialisation_round_trips_both_units() -> None:
    for unit in ("grapheme", "codepoint"):
        view = EvaluationView(
            name="v",
            candidate_types=frozenset({ArtifactType.RAW_TEXT}),
            character_unit=unit,  # type: ignore[arg-type]
        )
        text = view.model_dump_json()
        assert f'"character_unit":"{unit}"' in text
        assert EvaluationView.model_validate_json(text) == view
        assert view.model_dump_json() == text


def test_a_run_result_without_the_unit_is_a_refused_older_schema() -> None:
    """Le sens d'« absent » (points de code) ne survit pas au schéma 9 : un
    RunResult d'avant est refusé, jamais relu au nouveau défaut."""
    from cinoc.evaluation.result import RunResult

    with pytest.raises(ValueError, match="schéma v8"):
        RunResult.model_validate({"schema_version": 8, "manifest": {}})


def test_restamped_reference_files_declare_codepoint() -> None:
    """Les RunResult restampés de 8 à 9 sans re-notation ont été notés en points de
    code : chacune de leurs vues le déclare, et l'empreinte de leur protocole,
    recalculée du corps stocké, est celle qu'ils citent."""
    import hashlib
    import json

    from cinoc.domain.artifacts import native_json_bytes

    files = [
        _REPO / "deploy" / "reports" / "demonstration.json",
        *sorted((_REPO / "campaigns" / "2026-11-26-reference" / "v8").glob("*.json")),
    ]
    assert len(files) == 4
    for path in files:
        manifest = json.loads(path.read_text(encoding="utf-8"))["manifest"]
        assert manifest["view_specs"]
        assert {v["character_unit"] for v in manifest["view_specs"]} == {"codepoint"}
        body = {k: v for k, v in manifest["protocol"].items() if k != "digest"}
        digest = hashlib.sha256(native_json_bytes(body)).hexdigest()
        assert digest == manifest["protocol"]["digest"], path


def test_unknown_unit_is_refused() -> None:
    with pytest.raises(ValidationError):
        EvaluationView(
            name="v",
            candidate_types=frozenset({ArtifactType.RAW_TEXT}),
            character_unit="syllable",  # type: ignore[arg-type]
        )


def test_protocol_digest_depends_on_the_unit_and_is_stable() -> None:
    def digest(unit: str) -> str:
        view = EvaluationView(
            name="v",
            candidate_types=frozenset({ArtifactType.RAW_TEXT}),
            metric_names=("cer",),
            character_unit=unit,  # type: ignore[arg-type]
        )
        return ProtocolDefinition.of(
            EvaluationSpec(views=(view,)), MetricRegistry()
        ).digest

    assert digest("codepoint") == digest("codepoint")
    assert digest("grapheme") == digest("grapheme")
    assert digest("codepoint") != digest("grapheme")


def test_reference_corpus_is_identical_in_both_units() -> None:
    """``corpus/37-GT-BNL`` : un texte français NFC se segmente en autant de
    graphèmes que de points de code, donc tout CER est le même, et la sortie
    éprouvée (une lettre sur sept omise) donne les mêmes comptes."""
    texts = []
    for xml in sorted((_REPO / "corpus" / "37-GT-BNL").glob("*.xml")):
        words = re.findall(r'CONTENT="([^"]*)"', xml.read_text(encoding="utf-8"))
        texts.append(unicodedata.normalize("NFC", " ".join(map(html.unescape, words))))
    assert texts
    for text in texts:
        assert graphemes(text) == list(text)
        hyp = "".join(c for i, c in enumerate(text) if i % 7)
        a = cer.fn(_ctx(text, hyp, "codepoint"))
        b = cer.fn(_ctx(text, hyp, "grapheme"))
        assert a.stat == b.stat
