"""D-452 : ``rewrite_rate``, la part des sondes de fidélité que la sortie réécrit.

Chaque valeur est comptée à la main : une sonde copiée ne coûte rien, une sonde
corrigée, modernisée, archaïsée ou omise compte une réécriture, une forme qui revient
deux fois compte deux occurrences.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cinoc.domain.documents import DocumentRef, FidelityProbe
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.metrics.rewrite import occurrences, rewrite_counts, rewrite_rate
from cinoc.evaluation.statistics import Proportion


def _ctx(reference: str, hypothesis: str, *probes: FidelityProbe) -> DocContext:
    return DocContext(
        document_id="d", reference=reference, hypothesis=hypothesis, probes=probes
    )


def _stat(reference: str, hypothesis: str, *forms: str) -> tuple[int, int]:
    probes = tuple(FidelityProbe(form=f, kind="other") for f in forms)
    observation = rewrite_rate.fn(_ctx(reference, hypothesis, *probes))
    assert observation is not None
    assert isinstance(observation.stat, Proportion)
    return observation.stat.count, observation.stat.total


def test_a_copied_probe_costs_nothing() -> None:
    observation = rewrite_rate.fn(
        _ctx(
            "il a ponr toujours",
            "il a ponr toujours",
            FidelityProbe(form="ponr", kind="misprint"),
        )
    )
    assert observation is not None
    assert observation.value == 0.0
    assert _stat("il a ponr toujours", "il a ponr toujours", "ponr") == (0, 1)


def test_a_misprint_corrected_by_the_output_is_one_of_one() -> None:
    assert _stat("il a ponr toujours", "il a pour toujours", "ponr") == (1, 1)
    observation = rewrite_rate.fn(
        _ctx(
            "il a ponr toujours",
            "il a pour toujours",
            FidelityProbe(form="ponr", kind="misprint"),
        )
    )
    assert observation is not None and observation.value == 1.0


def test_an_old_spelling_modernised() -> None:
    assert _stat("il donneroit tout", "il donnerait tout", "donneroit") == (1, 1)


def test_a_modern_spelling_archaised() -> None:
    assert _stat("il avait dit", "il avoit dit", "avait") == (1, 1)


def test_a_probe_occurring_twice_with_one_rewritten_is_one_of_two() -> None:
    assert _stat(
        "avoit dit qu'il avoit tout", "avoit dit qu'il avait tout", "avoit"
    ) == (1, 2)


def test_a_probe_the_output_omits_counts_as_rewritten() -> None:
    assert _stat("il a ponr toujours", "il a toujours", "ponr") == (1, 1)
    # Une sortie vide (page perdue) réécrit toutes les occurrences.
    assert _stat("ponr et ponr", "", "ponr") == (2, 2)


def test_a_character_inserted_inside_the_form_is_a_rewrite() -> None:
    assert _stat("ponr", "ponXr", "ponr") == (1, 1)


def test_text_around_the_form_does_not_count() -> None:
    # Une espace en trop avant la sonde et une faute à côté ne la touchent pas.
    assert _stat("ab ponr cd", "ab  ponr cx", "ponr") == (0, 1)


def test_several_probes_add_their_occurrences() -> None:
    # ``ponr`` corrigée, ``donneroit`` copiée : 1 réécriture sur 2.
    assert _stat(
        "ponr et donneroit", "pour et donneroit", "ponr", "donneroit"
    ) == (1, 2)


def test_without_probe_the_metric_is_not_applicable() -> None:
    assert rewrite_rate.fn(_ctx("ponr", "pour")) is None


def test_a_probe_absent_from_the_reference_adds_no_occurrence() -> None:
    assert rewrite_counts("il a dit", "il a dit", ("ponr",)) == Proportion(
        count=0, total=0
    )


def test_occurrences_are_left_to_right_and_do_not_overlap() -> None:
    assert occurrences("aaaa", "aa") == [0, 2]
    assert occurrences("abc", "") == []
    assert occurrences("ab ab", "ab") == [0, 3]


def test_the_statistic_is_the_micro_numerator_and_denominator() -> None:
    assert rewrite_rate.terms is not None
    stat = Proportion(count=1, total=2)
    assert rewrite_rate.terms(stat) == (1, 2)


def test_the_value_is_deterministic() -> None:
    probes = (FidelityProbe(form="avoit", kind="old_spelling"),)
    first = rewrite_rate.fn(_ctx("avoit dit avoit", "avait dit avoit", *probes))
    again = rewrite_rate.fn(_ctx("avoit dit avoit", "avait dit avoit", *probes))
    assert first == again
    assert first is not None and first.value == 0.5


# --- la forme des sondes -----------------------------------------------------


def test_probe_shape_is_minimal_and_strict() -> None:
    probe = FidelityProbe(form="ponr", kind="misprint", note="vu sur l'image")
    assert probe.model_dump(mode="json") == {
        "form": "ponr",
        "kind": "misprint",
        "note": "vu sur l'image",
    }
    assert FidelityProbe(form="ponr", kind="other").model_dump(mode="json") == {
        "form": "ponr",
        "kind": "other",
    }
    with pytest.raises(ValidationError):
        FidelityProbe(form="ponr", kind="typo")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        FidelityProbe(form="ponr", kind="other", extra=1)  # type: ignore[call-arg]


def test_a_blank_form_is_refused() -> None:
    from cinoc.domain.errors import CorpusSpecError

    with pytest.raises(CorpusSpecError, match="vide"):
        FidelityProbe(form="  ", kind="other")
    with pytest.raises(ValidationError):
        FidelityProbe(form="", kind="other")


def test_a_document_without_probe_keeps_its_serialisation() -> None:
    plain = DocumentRef(id="d")
    assert "probes" not in plain.model_dump(mode="json")
    probed = DocumentRef(
        id="d", probes=(FidelityProbe(form="ponr", kind="misprint"),)
    )
    assert probed.model_dump(mode="json")["probes"] == [
        {"form": "ponr", "kind": "misprint"}
    ]
    assert DocumentRef.model_validate(probed.model_dump(mode="json")) == probed
