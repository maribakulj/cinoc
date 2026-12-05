"""Le tri des pages du contrôle de segmentation (QC segmentation Q8, D-327) : tests
à réponse connue — coût, bornes, étiquettes aux cas limites, strates et grappes.
"""

from __future__ import annotations

import math
from statistics import NormalDist

import pytest
from pydantic import ValidationError

from cinoc.domain.evaluation import EvaluationSpec, TriageRule
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.qc_payloads import SegmentationTriagePayload
from cinoc.evaluation.result import MetricScore, RunDocumentResult
from cinoc.evaluation.statistics import EditCounts
from cinoc.evaluation.triage import triage_analysis

_RULE = TriageRule(
    view="texte", metric="cer", kept="GG", ideal="VV", threshold=0.02, confidence=0.95
)
_Z = NormalDist().inv_cdf(0.975)


def _score(edits: int, n: int, *, complete: bool = True) -> MetricScore:
    return MetricScore(
        metric="cer",
        value=edits / n if n else None,
        scalar_reason=None if n else "zero_denominator",
        stat=EditCounts(
            substitutions=edits, deletions=0, insertions=0, reference_length=n
        ),
        applicability="applicable",
        availability="available",
        validity="valid" if complete else "partial_output",
    )


def _doc(
    pipeline: str, doc: str, edits: int, n: int, *, stratum: str | None = "monographie",
    cluster: str | None = None, complete: bool = True,
) -> RunDocumentResult:  # fmt: skip
    return RunDocumentResult(
        document_id=doc, pipeline=pipeline, view="texte",
        scores=(_score(edits, n, complete=complete),), stratum=stratum, cluster=cluster,
    )  # fmt: skip


def _payload(
    *documents: RunDocumentResult, rule: TriageRule = _RULE
) -> SegmentationTriagePayload:
    payload = triage_analysis(rule, documents).payload
    assert isinstance(payload, SegmentationTriagePayload)
    return payload


def _half(k: int, v: int, n: int) -> float:
    pk, pv = k / n, v / n
    return _Z * math.sqrt((pk * (1 - pk) + pv * (1 - pv)) / n)


def test_the_cost_and_its_bounds_are_the_declared_formula() -> None:
    (page,) = _payload(_doc("GG", "p", 300, 10_000), _doc("VV", "p", 100, 10_000)).pages
    assert page.cost == pytest.approx(0.02)
    half = _half(300, 100, 10_000)
    assert (page.low, page.high) == (
        pytest.approx(0.02 - half),
        pytest.approx(0.02 + half),
    )
    assert page.label == "undetermined"  # le seuil tombe dans l'intervalle


@pytest.mark.parametrize(
    ("kept", "label"),
    [
        (100, "keep"),  # coût nul : la borne haute reste sous 2 points
        (1_000, "resegment"),  # 9 points : la borne basse dépasse 2 points
    ],
)
def test_clear_pages_are_labelled(kept: int, label: str) -> None:
    (page,) = _payload(
        _doc("GG", "p", kept, 10_000), _doc("VV", "p", 100, 10_000)
    ).pages
    assert page.label == label


def test_a_bound_equal_to_the_threshold_keeps_the_page() -> None:
    """La borne haute qui **touche** le seuil ne le dépasse pas : ``keep``. Seuil
    posé exactement sur la borne haute d'une page connue."""
    k, v, n = 120, 100, 10_000
    high = (k - v) / n + _half(k, v, n)
    rule = _RULE.model_copy(update={"threshold": high})
    (page,) = _payload(_doc("GG", "p", k, n), _doc("VV", "p", v, n), rule=rule).pages
    assert page.high == rule.threshold and page.label == "keep"


@pytest.mark.parametrize(
    "documents",
    [
        (_doc("GG", "p", 10, 100),),  # VV n'a pas noté la page
        (_doc("GG", "p", 10, 100), _doc("VV", "p", 5, 100, complete=False)),
        (_doc("GG", "p", 0, 0), _doc("VV", "p", 0, 0)),  # aucun caractère
    ],
)
def test_a_page_without_both_measures_is_unmeasured(
    documents: tuple[RunDocumentResult, ...],
) -> None:
    (page,) = _payload(*documents, _doc("VV", "autre", 0, 10)).pages
    assert page.label == "unmeasured" and page.cost is None


def test_the_resegmentation_gain_is_published_when_named() -> None:
    rule = _RULE.model_copy(update={"resegmented": "NN"})
    (page,) = _payload(
        _doc("GG", "p", 500, 10_000), _doc("VV", "p", 100, 10_000),
        _doc("NN", "p", 200, 10_000), rule=rule,
    ).pages  # fmt: skip
    assert page.gain == pytest.approx(0.03) and page.rate_resegmented == 0.02


def test_strata_count_labels_and_use_clusters() -> None:
    """Deux volumes de deux pages, une strate : quatre pages, deux grappes ; le coût
    micro est Σ éditions / Σ caractères."""
    documents = []
    for doc, cluster, kept in (
        ("a1", "A", 1_000),
        ("a2", "A", 900),
        ("b1", "B", 100),
        ("b2", "B", 110),
    ):
        documents += [
            _doc("GG", doc, kept, 10_000, cluster=cluster),
            _doc("VV", doc, 100, 10_000, cluster=cluster),
        ]
    documents.append(_doc("GG", "seule", 10, 100, stratum=None))
    payload = _payload(*documents)
    mono, none = payload.strata
    assert mono.stratum == "monographie" and none.stratum is None
    assert (mono.keep, mono.resegment, mono.undetermined, mono.unmeasured) == (
        2,
        2,
        0,
        0,
    )
    assert mono.clusters == 2
    assert mono.cost == pytest.approx((900 + 800 + 0 + 10) / 40_000)
    assert mono.median_cost == pytest.approx((0.001 + 0.08) / 2)
    assert mono.n_draws is None  # deux grappes : échanges énumérés
    assert none.unmeasured == 1 and none.cost is None


def test_the_rule_is_published_with_the_labels() -> None:
    payload = _payload(_doc("GG", "p", 1, 10), _doc("VV", "p", 1, 10))
    assert (payload.kept, payload.ideal, payload.threshold, payload.confidence) == (
        "GG", "VV", 0.02, 0.95,
    )  # fmt: skip


def test_a_rule_naming_an_unscored_pipeline_is_refused() -> None:
    with pytest.raises(EvaluationError, match="absent"):
        triage_analysis(_RULE, (_doc("GG", "p", 1, 10),))


def test_a_metric_without_edit_counts_is_refused() -> None:
    from cinoc.evaluation.statistics import Proportion

    rule = _RULE.model_copy(update={"metric": "line_split_rate"})
    score = MetricScore(
        metric="line_split_rate", value=0.5, stat=Proportion(count=1, total=2),
        applicability="applicable", availability="available", validity="valid",
    )  # fmt: skip
    docs = [
        RunDocumentResult(document_id="p", pipeline=p, view="texte", scores=(score,))
        for p in ("GG", "VV")
    ]
    with pytest.raises(EvaluationError, match="éditions"):
        triage_analysis(rule, docs)


def test_the_rule_needs_distinct_pipelines_and_a_declared_level() -> None:
    with pytest.raises(ValidationError):
        TriageRule(
            view="t", metric="cer", kept="A", ideal="A", threshold=0.02, confidence=0.95
        )
    with pytest.raises(ValidationError):
        TriageRule(
            view="t", metric="cer", kept="A", ideal="B", threshold=0.02, confidence=0.5
        )


def test_a_spec_without_rule_serializes_as_before() -> None:
    assert "triage" not in EvaluationSpec().model_dump()
    assert EvaluationSpec(triage=_RULE).model_dump()["triage"]["threshold"] == 0.02


def test_error_counts_are_read_as_edits() -> None:
    """La campagne trie sur ``reference_region_cer`` : (erreurs, n_réf)."""
    from cinoc.evaluation.statistics import ErrorCounts

    rule = _RULE.model_copy(update={"metric": "reference_region_cer"})
    docs = [
        RunDocumentResult(
            document_id="p",
            pipeline=p,
            view="texte",
            scores=(
                MetricScore(
                    metric="reference_region_cer",
                    value=e / 100,
                    stat=ErrorCounts(errors=e, reference_length=100),
                    applicability="applicable",
                    availability="available",
                    validity="valid",
                ),
            ),
        )  # fmt: skip
        for p, e in (("GG", 30), ("VV", 10))
    ]
    (page,) = _payload(*docs, rule=rule).pages
    assert page.cost == pytest.approx(0.2)


def test_the_runner_triages_when_the_spec_declares_a_rule(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """De bout en bout : deux sorties d'une page, la règle déclarée dans la spec,
    l'analyse ``segmentation_triage`` dans le résultat."""
    from datetime import UTC, datetime

    from cinoc.domain.artifacts import Artifact, ArtifactType
    from cinoc.domain.corpus import CorpusSpec
    from cinoc.domain.documents import DocumentRef, GroundTruthRef
    from cinoc.domain.evaluation import EvaluationView
    from cinoc.domain.layout import (
        BBox,
        CanonicalLayout,
        Geometry,
        LayoutPage,
        Line,
        Region,
    )
    from cinoc.domain.run import RunManifest
    from cinoc.evaluation.registry import MetricRegistry, register_default_metrics
    from cinoc.evaluation.runner import evaluate_run
    from tests.declared_specs import declared_pipeline

    def layout(*texts: str) -> CanonicalLayout:
        lines = tuple(
            Line(
                text=t,
                geometry=Geometry(
                    bbox=BBox(x=50, y=100 + 60 * k, width=400, height=40)
                ),
            )
            for k, t in enumerate(texts)
        )
        return CanonicalLayout(pages=(LayoutPage(width=1000, height=1000, regions=(
            Region(id="r", lines=lines, geometry=Geometry(
                bbox=BBox(x=40, y=90, width=420, height=200),
            )),
        )),))  # fmt: skip

    paths = {}
    for name, value in (
        ("gt", layout("abcde", "fghij")),
        ("GG", layout("abcde")),
        ("VV", layout("abcde", "fghij")),
    ):
        paths[name] = tmp_path / f"{name}.json"
        paths[name].write_bytes(value.model_dump_json().encode())
    fixed = datetime(2026, 1, 1, tzinfo=UTC)
    registry = MetricRegistry()
    register_default_metrics(registry)
    rule = TriageRule(
        view="structure", metric="reference_region_cer", kept="GG", ideal="VV",
        threshold=0.02, confidence=0.95,
    )  # fmt: skip
    result = evaluate_run(
        corpus=CorpusSpec(name="c", documents=(DocumentRef(
            id="d", ground_truths=(
                GroundTruthRef(type=ArtifactType.LAYOUT, uri=str(paths["gt"])),
            ),
        ),)),
        evaluation=EvaluationSpec(views=(EvaluationView(
            name="structure", candidate_types=frozenset({ArtifactType.LAYOUT}),
            metric_names=("reference_region_cer",),
        ),), triage=rule),
        pipeline_outputs={p: {"d": {"ocr": {ArtifactType.LAYOUT: Artifact(
            id=p, document_id="d", type=ArtifactType.LAYOUT, uri=str(paths[p]),
        )}}} for p in ("GG", "VV")},
        registry=registry,
        manifest=RunManifest(
            run_id="r", corpus_name="c", n_documents=1,
            pipeline_specs=(declared_pipeline("GG"), declared_pipeline("VV")),
            code_version="1.0", started_at=fixed, completed_at=fixed,
        ),
    )  # fmt: skip
    (analysis,) = [
        a for a in result.analyses if a.payload.kind == "segmentation_triage"
    ]
    (page,) = analysis.payload.pages  # type: ignore[union-attr]
    # « fghij » et son saut de ligne manquent : 6 éditions sur 11 caractères.
    assert page.document_id == "d" and page.cost == pytest.approx(6 / 11)
    assert page.label == "resegment"
