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


def test_view_default_is_codepoint_and_absent_from_json() -> None:
    view = EvaluationView(name="v", candidate_types=frozenset({ArtifactType.RAW_TEXT}))
    assert view.character_unit == "codepoint"
    assert "character_unit" not in view.model_dump(mode="json")
    graph = view.model_copy(update={"character_unit": "grapheme"})
    assert graph.model_dump(mode="json")["character_unit"] == "grapheme"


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
