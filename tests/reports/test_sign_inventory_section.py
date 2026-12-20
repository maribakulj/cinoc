"""Section « écarts systématiques » : tableau signe × référence × pipelines."""

from __future__ import annotations

from datetime import UTC, datetime

from cinoc.domain.run import RunManifest
from cinoc.evaluation.analysis import (
    Analysis,
    PipelineSign,
    SignInventoryPayload,
    SignRow,
)
from cinoc.evaluation.result import RunResult
from cinoc.reports.section import SectionContext
from cinoc.reports.sections.sign_inventory import SignInventorySection

FIXED = datetime(2026, 1, 1, tzinfo=UTC)


def _result() -> RunResult:
    row = SignRow(
        sign="’",
        reference_count=6693,
        reference_documents=724,
        verdict="one",
        pipelines=(
            PipelineSign(pipeline="pero", count=12, documents=5, flagged=True),
            PipelineSign(pipeline="flash", count=6000, documents=700, flagged=False),
        ),
    )
    payload = SignInventoryPayload(
        min_count=20,
        min_documents=10,
        ratio=8.0,
        n_documents=820,
        n_flagged=1,
        pipelines=("pero", "flash"),
        signs=(row,),
    )
    manifest = RunManifest(
        run_id="r",
        corpus_name="c",
        n_documents=820,
        code_version="1.0",
        started_at=FIXED,
        completed_at=FIXED,
    )
    return RunResult(
        manifest=manifest,
        analyses=(Analysis(scope="corpus", view="text", payload=payload),),
    )


def test_renders_table_and_thresholds_fr() -> None:
    html = SignInventorySection().render(_result(), SectionContext(lang="fr"))
    assert html is not None
    assert "Écarts systématiques à trancher avant de lire les chiffres" in html
    assert "<code>’</code>" in html and "U+2019" in html
    assert "6693" in html and "(724)" in html
    assert "<strong>12</strong>" in html  # écart signalé en gras
    assert "au moins 20 occurrences dans au moins 10 documents" in html
    assert "heuristique" in html.lower()


def test_renders_in_english_and_is_deterministic() -> None:
    en = SignInventorySection().render(_result(), SectionContext(lang="en"))
    assert en is not None
    assert "Systematic differences to settle before reading the figures" in en
    assert "at least 20 occurrences in at least 10 documents" in en
    assert en == SignInventorySection().render(_result(), SectionContext(lang="en"))


def test_none_without_payload() -> None:
    empty = RunResult(manifest=_result().manifest)
    assert SignInventorySection().render(empty, SectionContext()) is None
