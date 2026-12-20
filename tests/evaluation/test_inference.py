"""Inférence conditionnelle : lignes appariées, Holm par famille déclarée, motifs
de non-estimabilité, charges utiles (tranche I, ``CONTRATS.md`` § 2.1 d).

Les procédures (SF, rangs) ont leurs preuves dans ``test_inference_scipy_parity.py`` ;
l'assemblage de bout en bout (banc de documents, grappes, ordre, tirages) dans
``tests/adversarial/inference/``. Ici : l'assembleur sur des observations écrites à
la main.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cinoc.domain.evaluation import Hypothesis, InferenceFamilies
from cinoc.evaluation.aggregation import cluster_key
from cinoc.evaluation.analysis import PairedInferencePayload
from cinoc.evaluation.inference import (
    CorpusUnits,
    MetricSeries,
    holm_adjusted,
    paired_inference_analyses,
    plan_of,
)
from cinoc.evaluation.inference_payloads import PairedInferenceRow, RankAnalysisRow
from cinoc.evaluation.registry import MetricRegistry, register_default_metrics
from cinoc.evaluation.statistics import EditCounts, MatchCounts

IDS = [f"d{i:02d}" for i in range(8)]


def _registry() -> MetricRegistry:
    registry = MetricRegistry()
    register_default_metrics(registry)
    return registry


def _edit(errors: int, length: int) -> EditCounts:
    return EditCounts(
        substitutions=errors, deletions=0, insertions=0, reference_length=length
    )


def _series(metric: str, **columns: list[object]) -> MetricSeries:
    found = _registry().document_metric(metric)
    assert found is not None
    return MetricSeries("v", found, tuple(columns), columns)  # type: ignore[arg-type]


def _corpus(n: int = 8) -> CorpusUnits:
    ids = IDS[:n]
    return CorpusUnits(ids, [cluster_key(None, i) for i in ids], "cluster", False)


def _rows(
    series: list[MetricSeries],
    families: InferenceFamilies | None,
    *,
    exploratory: bool = False,
    documents: int = 8,
) -> list[PairedInferenceRow]:
    analyses = paired_inference_analyses(
        series, _corpus(documents), plan_of(families, exploratory=exploratory)
    )
    return [row for a in analyses for row in a.payload.rows]  # type: ignore[union-attr]


def _cer_series() -> MetricSeries:
    lengths = [100, 80, 120, 60, 140, 90, 110, 70]
    return _series(
        "cer",
        A=[_edit(7 + i % 3, n) for i, n in enumerate(lengths)],
        B=[_edit(3, n) for n in lengths],
        C=[_edit(3, n) for n in lengths],
    )


def _hyp(a: str, b: str, estimand: str = "micro", metric: str = "cer") -> Hypothesis:
    return Hypothesis(view="v", metric=metric, estimand=estimand, pair=(a, b))  # type: ignore[arg-type]


def test_holm_matches_the_step_down_definition() -> None:
    p = [0.01, 0.04, 0.03, 0.005, 0.5]
    assert holm_adjusted(p) == pytest.approx((0.04, 0.09, 0.09, 0.025, 0.5))
    assert holm_adjusted([]) == ()
    assert holm_adjusted([0.6, 0.7]) == (1.0, 1.0)  # plafonnée à 1


def test_without_declaration_nothing_is_confirmatory_and_nothing_is_computed() -> None:
    series = [_cer_series()]
    assert _rows(series, None) == []  # aucune ligne par défaut hors famille
    rows = _rows(series, None, exploratory=True)
    assert {r.status for r in rows} == {"exploratory"}
    assert all(r.p_holm is None and r.family is None for r in rows)
    assert len(rows) == 6  # 3 paires × (micro, macro)


def test_the_family_is_the_declared_one_not_the_computed_one() -> None:
    """m est la taille de la déclaration : B et C identiques (Δ nul, variance
    nulle) ne sortent pas de la famille — Holm les voit avec p = 1."""
    declared = InferenceFamilies(primary=(_hyp("A", "B"), _hyp("B", "C")))
    ab, bc = _rows([_cer_series()], declared)
    assert (ab.family, bc.family) == ("primary", "primary")
    assert bc.delta == 0.0 and bc.p == 1.0 and bc.p_holm == 1.0
    assert ab.p_holm == pytest.approx(min(1.0, 2 * ab.p))  # type: ignore[operator]
    payload = paired_inference_analyses(
        [_cer_series()], _corpus(), plan_of(declared, exploratory=False)
    )[0].payload
    assert isinstance(payload, PairedInferencePayload)
    (family,) = payload.families
    assert (family.m, family.n0_required) == (2, 7)


def test_primary_and_secondary_are_corrected_separately() -> None:
    both = InferenceFamilies(
        primary=(_hyp("A", "B"),), secondary=(_hyp("A", "C"), _hyp("A", "B", "macro"))
    )
    ab, ac, macro = _rows([_cer_series()], both)
    assert ab.p_holm == ab.p  # m = 1
    assert (ac.family, macro.family) == ("secondary", "secondary")
    assert ac.p_holm == pytest.approx(min(1.0, 2 * ac.p))  # type: ignore[operator]


def test_a_hypothesis_denominator_micro_is_not_estimable_but_keeps_its_place() -> None:
    f1 = _series(
        "ner_f1",
        A=[MatchCounts(tp=2, fp=4, fn=0)] * 8,
        B=[MatchCounts(tp=2, fp=0, fn=0)] * 8,
    )
    declared = InferenceFamilies(primary=(_hyp("A", "B", metric="ner_f1"),))
    (micro,) = _rows([f1], declared)
    assert micro.status == "not_estimable" and micro.reason == "hypothesis_denominator"
    assert micro.p is None and micro.ci_low is None and micro.p_holm is None
    assert micro.delta == pytest.approx(2 * 2 / (4 + 4) - 1.0)  # F1 micro A − B
    assert micro.n_eff_ref == pytest.approx(8.0)  # levier lu sur tp + fn
    macro_family = InferenceFamilies(primary=(_hyp("A", "B", "macro", "ner_f1"),))
    (macro,) = _rows([f1], macro_family)
    assert macro.status == "confirmatory" and macro.p is not None


def test_a_metric_without_macro_has_no_macro_row() -> None:
    precision = _series(
        "bow_precision",
        A=[MatchCounts(tp=2, fp=1, fn=0)] * 8,
        B=[MatchCounts(tp=2, fp=0, fn=0)] * 8,
    )
    declared = InferenceFamilies(primary=(_hyp("A", "B", "macro", "bow_precision"),))
    (row,) = _rows([precision], declared)
    assert (row.status, row.reason, row.delta) == ("not_estimable", "no_macro", None)


def test_a_pipeline_outside_the_view_or_without_common_unit_says_why() -> None:
    series = _series(
        "cer",
        A=[_edit(1, 10)] * 4 + [None] * 4,
        B=[None] * 4 + [_edit(2, 10)] * 4,
    )
    outside = InferenceFamilies(primary=(_hyp("A", "Z"), _hyp("A", "B")))
    unknown, empty = _rows([series], outside)
    assert unknown.reason == "not_in_view" and unknown.n_units == 0
    assert empty.reason == "empty_support" and empty.p_holm is None


def test_a_zero_reference_micro_has_no_denominator() -> None:
    series = _series("cer", A=[_edit(0, 0)] * 3, B=[_edit(0, 0)] * 3)
    declared = InferenceFamilies(primary=(_hyp("A", "B"),))
    (row,) = _rows([series], declared, documents=3)
    assert row.reason == "zero_reference" and row.n_nonzero is None


def test_clusters_are_the_units_and_come_in_the_order_of_their_first_id() -> None:
    ids = IDS
    clusters = [cluster_key("zz" if i < 4 else "aa", d) for i, d in enumerate(ids)]
    corpus = CorpusUnits(ids, clusters, "cluster", True)
    declared = InferenceFamilies(primary=(_hyp("A", "B"),))
    (analysis,) = paired_inference_analyses(
        [_cer_series()], corpus, plan_of(declared, exploratory=False)
    )
    (row,) = analysis.payload.rows  # type: ignore[union-attr]
    assert (row.unit, row.n_units) == ("cluster", 2)
    assert corpus.groups(range(8)) == [[0, 1, 2, 3], [4, 5, 6, 7]]  # d00 avant d04


def test_payload_serialisation_is_deterministic() -> None:
    declared = InferenceFamilies(primary=(_hyp("A", "B"),), seed=3)
    first = paired_inference_analyses(
        [_cer_series()], _corpus(), plan_of(declared, exploratory=True)
    )
    second = paired_inference_analyses(
        [_cer_series()], _corpus(), plan_of(declared, exploratory=True)
    )
    assert [a.model_dump_json() for a in first] == [a.model_dump_json() for a in second]


def test_rows_refuse_incoherent_states() -> None:
    base = {
        "metric": "cer", "estimand": "micro", "pair": ("a", "b"), "unit": "document",
        "n_units": 3, "n_nonzero": 3,
    }
    with pytest.raises(ValidationError):  # confirmatoire sans p corrigée
        PairedInferenceRow(**base, status="confirmatory", p=0.2, family="primary")
    with pytest.raises(ValidationError):  # p corrigée hors famille déclarée
        PairedInferenceRow(**base, status="exploratory", p=0.2, p_holm=0.2)
    with pytest.raises(ValidationError):  # non estimable avec une p
        PairedInferenceRow(**base, status="not_estimable", p=0.2, reason="no_macro")
    with pytest.raises(ValidationError):  # tirages sans graine
        PairedInferenceRow(**base, status="exploratory", p=0.2, n_draws=9999)
    with pytest.raises(ValidationError):  # Friedman à deux pipelines
        RankAnalysisRow(
            metric="cer", test="friedman", pipelines=("a", "b"), p=0.5, n_documents=4
        )
    with pytest.raises(ValidationError):  # ni p ni motif
        RankAnalysisRow(
            metric="cer", test="wilcoxon", pipelines=("a", "b"), n_documents=4,
            n_nonzero=2,
        )


#: § 2.1 d, table « famille de métriques → dénominateur » : le Δ micro n'est estimable
#: (SF) que pour un dénominateur fixé par la référence ; ``DocumentMetric.terms``
#: est cette déclaration.
_REFERENCE_DENOMINATOR = {
    "cer", "cer_diplo", "wer", "wer_words", "punct_er", "ins_rate", "del_rate",
    # taux d'édition
    "region_cer", "line_identity_cer",  # texte par région
    "bow_recall",  # rappel (aucune métrique « rappel NER » n'est enregistrée)
    "searchability", "diacritic_err", "mufi_err", "rewrite_rate", "hcpr",
    "numseq_strict", "numseq_value", "line_identity_coverage",
    "reading_order_coverage",  # proportions
    # fusions, scissions, recouvrements : (k, n) sur les régions de la référence
    "region_ref_overlap", "region_merge_rate", "region_split_rate",
    "region_merge_allowable_rate", "region_split_allowable_rate",
    # lignes coupées, fusionnées, texte manqué : sur les lignes de la référence
    "line_split_rate", "line_merge_rate", "line_missed_char_rate",
    "reference_region_cer",  # caractères des régions de la référence
    "reference_group_cer",  # idem, par groupe
}  # fmt: skip
_HYPOTHESIS_DENOMINATOR = {
    "mer", "cmer",  # finalisation non linéaire
    "char_accuracy", "word_accuracy", "fca",  # exactitudes
    "ner_f1", "ner_f1_exact", "bow_f1", "region_detection",  # F1
    "bow_precision", "unanchored_trigrams", "air", "reading_order_tau",
    "line_detection",  # F1
    "line_spurious_rate", "line_cross_region_rate",  # sur les lignes de la sortie
    "line_outside_reference_rate",
    "baseline_deviation_rate", "line_misorder_rate",  # sur les paires
}  # fmt: skip


def test_terms_are_declared_exactly_for_reference_denominators() -> None:
    from cinoc.evaluation.archaic import DEFAULT_ARCHAIC_LIST, resolve_archaic_list
    from cinoc.evaluation.metrics.archaic import make_hcpr_metric

    registry = _registry()
    registry.register_document_metric(
        make_hcpr_metric(resolve_archaic_list(DEFAULT_ARCHAIC_LIST).chars)
    )
    metrics = {n: registry.document_metric(n) for n in registry.names()}
    assert set(metrics) == _REFERENCE_DENOMINATOR | _HYPOTHESIS_DENOMINATOR
    with_terms = {n for n, m in metrics.items() if m is not None and m.terms}
    assert with_terms == _REFERENCE_DENOMINATOR
    # Pas de macro : le scalaire dépend de la sortie (précisions, trigrammes, air, τ,
    # parts des lignes de la sortie).
    no_macro = {n for n, m in metrics.items() if m is not None and not m.macro}
    assert no_macro == {
        "bow_precision", "unanchored_trigrams", "air", "reading_order_tau",
        "line_spurious_rate", "line_cross_region_rate", "line_outside_reference_rate",
        "baseline_deviation_rate", "line_misorder_rate",
    }
