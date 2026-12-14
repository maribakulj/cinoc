"""Deux runs sont-ils comparables ? Chaque différence est nommée (I2, D-425)."""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.app.results import load_run_result
from cinoc.domain.identity import CorpusIdentity
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.run_comparability import comparability

RUN = (
    Path(__file__).resolve().parents[2]
    / "campaigns/2026-11-26-reference/v8/bnl-sans-cle.run_result.json"
)


@pytest.fixture(scope="module")
def result() -> RunResult:
    return load_run_result(RUN)


def _with(result: RunResult, **manifest: object) -> RunResult:
    return result.model_copy(
        update={"manifest": result.manifest.model_copy(update=manifest)}
    )


def test_a_run_is_comparable_with_itself(result: RunResult) -> None:
    assert comparability(result, result) == ()


def test_each_difference_is_named(result: RunResult) -> None:
    m = result.manifest
    assert m.protocol is not None and m.corpus_identity is not None
    other = _with(
        result,
        failure_policy="empty_page" if m.failure_policy == "exclude" else "exclude",
        corpus_identity=CorpusIdentity("0" * 64),
        protocol={**m.protocol, "digest": "1" * 64},
        view_specs=(
            m.view_specs[0].model_copy(update={"normalization_profile": "nfc"}),
            *m.view_specs[1:],
        ),
    )
    kinds = [issue.kind for issue in comparability(result, other)]
    assert kinds == ["failure_policy", "corpus", "protocol", "view"]
    (view,) = [i for i in comparability(result, other) if i.kind == "view"]
    assert view.view == m.view_specs[0].name


def test_an_unpublished_corpus_identity_is_not_taken_for_equality(
    result: RunResult,
) -> None:
    older = _with(result, corpus_identity=None)
    (issue,) = comparability(result, older)
    assert issue.kind == "corpus_unknown" and issue.b is None
