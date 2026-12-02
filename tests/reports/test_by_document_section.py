"""Section by-document : groupage par document, data-bars, vide → ``None``."""

from __future__ import annotations

from datetime import UTC, datetime

from cinoc.domain.run import RunManifest
from cinoc.evaluation.result import (
    MetricScore,
    PipelineResult,
    RunDocumentResult,
    RunResult,
)
from cinoc.reports.section import SectionContext
from cinoc.reports.sections.by_document import DocumentSection

FIXED = datetime(2026, 1, 1, tzinfo=UTC)


def _doc(
    doc_id: str, pipeline: str, cer: float | None, view: str = "text"
) -> RunDocumentResult:
    return RunDocumentResult(
        document_id=doc_id,
        pipeline=pipeline,
        view=view,
        scores=(MetricScore(metric="cer", value=cer, support=1),),
    )


def _result(*documents: RunDocumentResult) -> RunResult:
    manifest = RunManifest(
        run_id="r",
        corpus_name="demo",
        n_documents=2,
        code_version="1.0",
        started_at=FIXED,
        completed_at=FIXED,
    )
    return RunResult(manifest=manifest, documents=documents)


def test_renders_per_document_rows_with_grouping() -> None:
    html = DocumentSection().render(
        _result(
            _doc("folio_1", "tesseract", 0.10),
            _doc("folio_1", "pero", 0.05),
            _doc("folio_2", "tesseract", 0.20),
        ),
        SectionContext(),
    )
    assert html is not None
    # vue unique → pas de libellé « Vue : » (porté par le héros ; pas de ressassage)
    assert "Vue :" not in html
    # les deux documents et les deux pipelines apparaissent
    for token in ("folio_1", "folio_2", "tesseract", "pero"):
        assert token in html
    # nom de document **groupé** : affiché une seule fois malgré 2 lignes
    assert html.count("folio_1") == 1
    # teinte relative au max de la colonne (0.20) : 0.10 → 0.5, 0.20 → 1.0
    assert 'style="--t:0.5"' in html
    assert 'style="--t:1.0"' in html


def test_multi_view_shows_localized_view_label() -> None:
    # >1 vue → le libellé « Vue : » réapparaît pour distinguer les tables ; EN.
    html = DocumentSection().render(
        _result(
            _doc("folio_1", "tesseract", 0.10),
            _doc("folio_1", "tesseract", 0.12, view="diplomatic"),
        ),
        SectionContext(lang="en"),
    )
    assert html is not None
    assert "View :" in html and "Vue :" not in html


def test_none_value_rendered_as_dash() -> None:
    # colonne avec données (tesseract 0.10) → gardée ; la valeur None (pero) → « — »
    # (une colonne *entièrement* None serait masquée — cf. nonempty_metric_indices)
    result = _result(_doc("f", "tesseract", 0.10), _doc("f", "pero", None))
    html = DocumentSection().render(result, SectionContext())
    assert html is not None
    assert "—" in html


def test_all_none_metric_column_is_hidden() -> None:
    # un métrique sans aucune valeur (tout None) ne doit pas encombrer avec des « — »
    result = _result(_doc("f", "tesseract", None), _doc("f", "pero", None))
    html = DocumentSection().render(result, SectionContext())
    assert html is not None
    assert "—" not in html  # colonne cer entièrement vide → masquée


def test_no_documents_returns_none() -> None:
    manifest = RunManifest(
        run_id="r",
        corpus_name="demo",
        n_documents=1,
        code_version="1.0",
        started_at=FIXED,
        completed_at=FIXED,
    )
    # des pipelines mais aucun détail par-document → section absente (no-orphan)
    result = RunResult(
        manifest=manifest,
        pipelines=(
            PipelineResult(line_outcomes_status=None, pipeline="t", view="text"),
        ),
    )
    assert DocumentSection().render(result, SectionContext()) is None
