"""Registre type-driven : sélection, idempotence, pas d'auto-peuplement."""

from __future__ import annotations

from cinoc.domain.artifacts import ArtifactType
from cinoc.evaluation.registry import MetricRegistry, register_default_metrics


def test_default_metrics_registration_is_idempotent() -> None:
    registry = MetricRegistry()
    register_default_metrics(registry)
    register_default_metrics(registry)
    assert registry.names() == (
        "air",
        "baseline_deviation_rate",
        "bow_f1",
        "bow_precision",
        "bow_recall",
        "cer",
        "cer_diplo",
        "char_accuracy",
        "cmer",
        "del_rate",
        "diacritic_err",
        "fca",
        "ins_rate",
        "line_cross_region_rate",
        "line_detection",
        "line_identity_cer",
        "line_identity_coverage",
        "line_merge_rate",
        "line_misorder_rate",
        "line_missed_char_rate",
        "line_outside_reference_rate",
        "line_split_rate",
        "line_spurious_rate",
        "mer",
        "mufi_err",
        "ner_f1",
        "ner_f1_exact",
        "numseq_strict",
        "numseq_value",
        "punct_er",
        "reading_order_coverage",
        "reading_order_tau",
        "reference_group_cer",
        "reference_region_cer",
        "region_cer",
        "region_detection",
        "region_merge_allowable_rate",
        "region_merge_rate",
        "region_ref_overlap",
        "region_split_allowable_rate",
        "region_split_rate",
        "rewrite_rate",
        "searchability",
        "unanchored_trigrams",
        "wer",
        "wer_words",
        "word_accuracy",
    )


def test_get_and_select_by_input_types() -> None:
    registry = MetricRegistry()
    register_default_metrics(registry)
    assert registry.document_metric("cer") is not None
    assert registry.document_metric("wer") is not None
    assert registry.document_metric("inconnue") is None
    selected = registry.for_input_types(
        ArtifactType.RAW_TEXT, ArtifactType.RAW_TEXT
    )
    assert {metric.name for metric in selected} == {
        "air",
        "bow_f1",
        "bow_precision",
        "bow_recall",
        "cer",
        "cer_diplo",
        "char_accuracy",
        "cmer",
        "del_rate",
        "diacritic_err",
        "fca",
        "unanchored_trigrams",
        "ins_rate",
        "wer",
        "wer_words",
        "word_accuracy",
        "mer",
        "mufi_err",
        "numseq_strict",
        "numseq_value",
        "punct_er",
        "rewrite_rate",
        "searchability",
    }
    layout_metrics = registry.for_input_types(
        ArtifactType.LAYOUT, ArtifactType.LAYOUT
    )
    assert {metric.name for metric in layout_metrics} == {
        "baseline_deviation_rate",
        "line_cross_region_rate",
        "line_detection",
        "line_identity_cer",
        "line_identity_coverage",
        "line_merge_rate",
        "line_misorder_rate",
        "line_missed_char_rate",
        "line_outside_reference_rate",
        "line_split_rate",
        "line_spurious_rate",
        "reading_order_coverage",
        "reading_order_tau",
        "reference_group_cer",
        "reference_region_cer",
        "region_cer",
        "region_detection",
        "region_merge_allowable_rate",
        "region_merge_rate",
        "region_ref_overlap",
        "region_split_allowable_rate",
        "region_split_rate",
    }
    entity_metrics = registry.for_input_types(
        ArtifactType.ENTITIES, ArtifactType.ENTITIES
    )
    assert {metric.name for metric in entity_metrics} == {"ner_f1", "ner_f1_exact"}


def test_fresh_registry_is_empty() -> None:
    assert MetricRegistry().names() == ()
