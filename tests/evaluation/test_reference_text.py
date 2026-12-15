"""``REFERENCE_TEXT`` (OCR de référence, ≠ vérité-terrain) en évaluation.

Lot C : une GT ``REFERENCE_TEXT`` (ex. OCR Gallica) **n'est pas scorée** par une
vue par défaut (pas de faux score d'exactitude) ; elle ne l'est que par une vue
*référence* dédiée qui déclare la projection ``reference_text → raw_text``
(opt-in explicite via le projecteur ``identity_text``).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.errors import CinocError, ProjectionError
from cinoc.domain.evaluation import (
    EvaluationSpec,
    EvaluationView,
    Hypothesis,
    InferenceFamilies,
)
from cinoc.domain.projection import ProjectionSpec
from cinoc.domain.run import RunManifest
from cinoc.evaluation.projectors import identity_text
from cinoc.evaluation.registry import MetricRegistry, register_default_metrics
from cinoc.evaluation.runner import evaluate_run
from tests.declared_specs import declared_pipeline

FIXED = datetime(2026, 1, 1, tzinfo=UTC)

_REFERENCE_PROJECTION = ProjectionSpec(
    source_type=ArtifactType.REFERENCE_TEXT,
    target_type=ArtifactType.RAW_TEXT,
    projector_name="identity_text",
)


def test_identity_text_returns_str_unchanged() -> None:
    assert identity_text("abc", {}) == "abc"


def test_identity_text_rejects_non_str() -> None:
    with pytest.raises(ProjectionError, match="identity_text"):
        identity_text(123, {})


def _registry() -> MetricRegistry:
    registry = MetricRegistry()
    register_default_metrics(registry)
    return registry


def _manifest() -> RunManifest:
    return RunManifest(
        run_id="r",
        corpus_name="c",
        n_documents=1,
        pipeline_specs=(
            declared_pipeline("ocr"),
        ),
        code_version="1.0",
        started_at=FIXED,
        completed_at=FIXED,
    )


def _run(
    tmp_path: Path,
    view: EvaluationView,
    *,
    manual: str | None = None,
    analyses: str | None = None,
) -> object:
    # Référence OCR "hello world" ; candidat "hello worlX" → 1 substitution.
    gt_path = tmp_path / "ref.gallica_ocr.txt"
    gt_path.write_text("hello world", encoding="utf-8")
    hyp_path = tmp_path / "hyp.txt"
    hyp_path.write_text("hello worlX", encoding="utf-8")
    hyp = Artifact(
        id="doc1:hyp", document_id="doc1", type=ArtifactType.RAW_TEXT, uri=str(hyp_path)
    )
    truths = [GroundTruthRef(type=ArtifactType.REFERENCE_TEXT, uri=str(gt_path))]
    if manual is not None:
        manual_path = tmp_path / "doc1.gt.txt"
        manual_path.write_text(manual, encoding="utf-8")
        truth = GroundTruthRef(type=ArtifactType.RAW_TEXT, uri=str(manual_path))
        truths.insert(0, truth)
    doc = DocumentRef(id="doc1", ground_truths=tuple(truths))
    return evaluate_run(
        corpus=CorpusSpec(name="c", documents=(doc,)),
        evaluation=EvaluationSpec(views=(view,), analyses=analyses),
        pipeline_outputs={"ocr": {"doc1": {"ocr": {ArtifactType.RAW_TEXT: hyp}}}},
        registry=_registry(),
        manifest=_manifest(),
    )


def test_reference_view_scores_against_reference_text(tmp_path: Path) -> None:
    # Vue référence : projection reference_text → raw_text déclarée → le candidat
    # est comparé à la référence OCR (CER = 1/11), score distinct et explicite.
    view = EvaluationView(
        name="référence OCR (pas une vérité-terrain manuelle)",
        candidate_types=frozenset({ArtifactType.RAW_TEXT}),
        projections_by_source_type={ArtifactType.REFERENCE_TEXT: _REFERENCE_PROJECTION},
        metric_names=("cer",),
    )
    result = _run(tmp_path, view)
    aggregate = result.principal_aggregate(result.pipelines[0])[0]  # type: ignore[attr-defined]
    assert aggregate.metric == "cer"
    assert aggregate.value == pytest.approx(1 / 11)
    assert aggregate.support == 1


def test_default_view_ignores_reference_text(tmp_path: Path) -> None:
    # Vue par défaut (aucune projection) : une GT REFERENCE_TEXT n'alimente PAS
    # la référence RAW_TEXT → non applicable (None), surtout pas un faux score.
    view = EvaluationView(
        name="text",
        candidate_types=frozenset({ArtifactType.RAW_TEXT}),
        metric_names=("cer",),
    )
    result = _run(tmp_path, view)
    aggregate = result.principal_aggregate(result.pipelines[0])[0]  # type: ignore[attr-defined]
    assert aggregate.value is None
    assert aggregate.support == 0


def test_reference_view_reads_the_ocr_reference_beside_a_manual_truth(
    tmp_path: Path,
) -> None:
    # Un corpus qui porte les deux : la vue référence compare à l'**autre OCR**,
    # pas à la transcription manuelle (elle redirait la vue ``texte`` sous un nom
    # qui le nie).
    view = EvaluationView(
        name="référence OCR (pas une vérité-terrain manuelle)",
        candidate_types=frozenset({ArtifactType.RAW_TEXT}),
        projections_by_source_type={ArtifactType.REFERENCE_TEXT: _REFERENCE_PROJECTION},
        metric_names=("cer",),
    )
    result = _run(tmp_path, view, manual="hello worlX")
    aggregate = result.principal_aggregate(result.pipelines[0])[0]  # type: ignore[attr-defined]
    assert aggregate.value == pytest.approx(1 / 11)


def _reference_view(*metrics: str) -> EvaluationView:
    return EvaluationView(
        name="référence OCR (pas une vérité-terrain manuelle)",
        candidate_types=frozenset({ArtifactType.RAW_TEXT}),
        projections_by_source_type={ArtifactType.REFERENCE_TEXT: _REFERENCE_PROJECTION},
        metric_names=metrics,
    )


def test_a_reference_view_carries_no_verdict(tmp_path: Path) -> None:
    """Toutes les analyses demandées : seules restent celles qui montrent où deux
    lectures diffèrent. « Erreur », « invention » et les tests n'y ont pas cours."""
    result = _run(tmp_path, _reference_view("cer", "wer"), analyses="toutes")
    kinds = {a.payload.kind for a in result.analyses}  # type: ignore[attr-defined]
    assert kinds <= {"document_texts", "document_lines", "comparison"}
    assert "document_texts" in kinds


def test_a_hypothesis_on_a_reference_view_is_refused() -> None:
    view = _reference_view("cer")
    declared = Hypothesis(
        view=view.name, metric="cer", estimand="micro", pair=("a", "b")
    )
    hypotheses = InferenceFamilies(primary=(declared,))
    with pytest.raises(CinocError, match="référence OCR"):
        hypotheses.check_against((view,), {"a", "b"})
