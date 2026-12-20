"""Inventaire des signes : une convention plantée est signalée, une vraie erreur
concentrée dans deux documents ne l'est pas (valeurs dérivées à la main)."""

from __future__ import annotations

from collections import Counter

from cinoc.evaluation.analysis import SignInventoryPayload
from cinoc.evaluation.sign_inventory import (
    MIN_DOCUMENTS,
    SignInventoryCollector,
    sign_counts,
)


def _payload(collector: SignInventoryCollector) -> SignInventoryPayload:
    analysis = collector.build("text")
    assert analysis is not None
    assert isinstance(analysis.payload, SignInventoryPayload)
    return analysis.payload


def _corpus(n_docs: int = 12) -> SignInventoryCollector:
    """Convention d'apostrophe et d'espace avant « ; » dans les 12 documents ; une
    vraie erreur (« _ » ×30) dans 2 documents seulement."""
    collector = SignInventoryCollector()
    for i in range(n_docs):
        ref = "l’an trois; l’an deux; l’an un; l’an dix; l’an neuf; "
        hyp = "l'an trois ; l'an deux ; l'an un ; l'an dix ; l'an neuf ; "
        if i < 2:
            hyp += "_" * 15
        collector.observe("eng", f"d{i}", ref * 1, hyp)
    return collector


def test_sign_counts_hand_derived() -> None:
    assert sign_counts("a b") == Counter()
    assert sign_counts("a ; b") == Counter({";": 1, "␣;": 1})
    assert sign_counts("« a (b") == Counter({"«": 1, "(": 1, "«␣": 1})
    assert sign_counts("l’an 1,5") == Counter({"’": 1, ",": 1})
    # Une espace en tête ou doublée n'est pas un contexte.
    assert sign_counts(" ;") == Counter({";": 1})
    assert sign_counts("a  ;") == Counter({";": 1})


def test_convention_flagged_error_not() -> None:
    payload = _payload(_corpus())
    flagged = {row.sign: row for row in payload.signs}
    assert {"’", "'", "␣;"} <= set(flagged)
    assert ";" not in flagged  # présent des deux côtés, à égalité
    assert "_" not in flagged  # 30 occurrences mais dans 2 documents
    curly = flagged["’"]
    assert (curly.reference_count, curly.reference_documents) == (60, 12)
    assert curly.pipelines[0].count == 0 and curly.pipelines[0].flagged
    assert flagged["␣;"].pipelines[0].count == 60
    assert flagged["␣;"].reference_count == 0
    # Un seul pipeline : jamais « plusieurs » ; ’ n'est que dans la VT.
    assert curly.verdict == "reference_only"
    assert flagged["'"].verdict == flagged["␣;"].verdict == "one"
    assert (payload.min_count, payload.min_documents) == (20, 10)


def test_below_document_threshold_nothing_flagged() -> None:
    assert _corpus(MIN_DOCUMENTS - 1).build("text") is None


def test_reference_only_and_several_pipelines() -> None:
    collector = SignInventoryCollector()
    for i in range(12):
        ref = "⸗ ⸗ ⸗ ⸗ ⸗ a"
        collector.observe("a", f"d{i}", ref, "a — a — a — a")
        collector.observe("b", f"d{i}", ref, "b — b — b — b")
    by_sign = {row.sign: row for row in _payload(collector).signs}
    assert by_sign["⸗"].verdict == "reference_only"
    assert by_sign["—"].verdict == "several"
    assert [p.flagged for p in by_sign["—"].pipelines] == [True, True]
    # Les plus partagés d'abord, puis le compte le plus haut.
    assert [r.sign for r in _payload(collector).signs][0] in {"⸗", "—"}


def test_failed_unit_does_not_widen_gap() -> None:
    """Un pipeline qui n'a rendu que 3 documents n'est pas jugé sur les autres."""
    collector = SignInventoryCollector()
    for i in range(12):
        collector.observe("full", f"d{i}", "a ’ ’ ’", "a ’ ’ ’")
    for i in range(3):
        collector.observe("part", f"d{i}", "a ’ ’ ’", "a ’ ’ ’")
    assert collector.build("text") is None


def test_deterministic_and_a_revisited_document_is_not_counted_twice() -> None:
    once = _corpus()
    twice = _corpus()
    for i in range(12):
        ref = "l’an trois; l’an deux; l’an un; l’an dix; l’an neuf; "
        hyp = "l'an trois ; l'an deux ; l'an un ; l'an dix ; l'an neuf ; "
        twice.observe("eng", f"d{i}", ref, hyp + ("_" * 15 if i < 2 else ""))
    assert once.build("text") == _corpus().build("text")
    assert once.build("text") == twice.build("text")
