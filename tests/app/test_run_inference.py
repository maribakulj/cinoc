"""Lire l'incertitude qu'un run publie, sans la recalculer (I2, D-425)."""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.app.results import load_run_result
from cinoc.app.run_inference import InferenceQuery, run_inference
from cinoc.app.run_query import RunQueryError
from cinoc.evaluation.inference_payloads import (
    PairedInferencePayload,
    RankAnalysesPayload,
)
from cinoc.evaluation.result import RunResult

RUN = (
    Path(__file__).resolve().parents[2]
    / "campaigns/2026-11-26-reference/v8/bnl-sans-cle.run_result.json"
)
E0, E5 = "E0 · tesseract", "E5 · qwen2.5vl:3b (local)"


@pytest.fixture(scope="module")
def result() -> RunResult:
    return load_run_result(RUN)


def test_every_published_row_is_read_and_none_is_invented(result: RunResult) -> None:
    report = run_inference(result, InferenceQuery())
    published_paired = [
        row
        for a in result.analyses
        if isinstance(a.payload, PairedInferencePayload)
        for row in a.payload.rows
    ]
    published_ranks = [
        row
        for a in result.analyses
        if isinstance(a.payload, RankAnalysesPayload)
        for row in a.payload.rows
    ]
    assert len(report.paired) == len(published_paired) > 0
    assert len(report.ranks) == len(published_ranks) > 0
    for line, row in zip(report.paired, published_paired, strict=True):
        assert line.model_dump(exclude={"view", "alpha"}) == row.model_dump()
    assert report.families  # Holm porte sur une famille déclarée


def test_the_declared_comparison_keeps_its_status_and_provenance(
    result: RunResult,
) -> None:
    report = run_inference(result, InferenceQuery(view="texte", metric="cer"))
    (line,) = report.paired
    assert (line.view, line.metric, set(line.pair)) == ("texte", "cer", {E0, E5})
    assert line.status == "confirmatory" and line.p_holm is not None


def test_pipelines_filter_rows_by_membership(result: RunResult) -> None:
    one = run_inference(result, InferenceQuery(pipelines=(E5,)))
    assert one.ranks and all(E5 in r.pipelines for r in one.ranks)
    pair = run_inference(result, InferenceQuery(pipelines=(E0, E5)))
    assert pair.ranks and all(set(r.pipelines) <= {E0, E5} for r in pair.ranks)


def test_a_view_without_inference_says_so(result: RunResult) -> None:
    stripped = result.model_copy(update={"analyses": ()})
    report = run_inference(stripped, InferenceQuery(view="texte"))
    assert not report.paired and not report.ranks
    assert report.views_without == ("texte",)


def test_unknown_names_are_refused_by_name(result: RunResult) -> None:
    with pytest.raises(RunQueryError, match="cerr"):
        run_inference(result, InferenceQuery(metric="cerr"))
    with pytest.raises(RunQueryError, match="nulle"):
        run_inference(result, InferenceQuery(pipelines=("nulle",)))
