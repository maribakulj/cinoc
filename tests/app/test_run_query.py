"""Interroger un run : trier et filtrer des observations publiées (D-405).

Le module ne calcule rien : chaque nombre rendu est un nombre du ``RunResult``,
avec sa provenance. Une question qui ne désigne rien est refusée en le nommant,
jamais servie comme une liste vide.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.app import run
from cinoc.app.demo import demo_run_spec, write_demo_corpus
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.run_query import (
    ObservationQuery,
    RunQueryError,
    document_detail,
    query_observations,
    run_overview,
)
from cinoc.evaluation.result import RunResult


@pytest.fixture(scope="module")
def result(tmp_path_factory: pytest.TempPathFactory) -> RunResult:
    root = tmp_path_factory.mktemp("demo")
    registry = ModuleRegistry()
    register_default_modules(registry)
    spec = demo_run_spec(write_demo_corpus(root))
    return run(spec, registry=registry, code_version="t", paths_root=root)


def test_the_overview_reads_the_published_aggregates(result: RunResult) -> None:
    overview = run_overview(result)
    assert overview.run_id == result.manifest.run_id
    assert set(overview.pipelines) == {e.pipeline for e in result.pipelines}
    entry = result.pipelines[0]
    principal = result.principal_aggregate(entry)[0]
    row = next(
        r
        for r in overview.aggregates
        if (r.pipeline, r.view, r.metric)
        == (entry.pipeline, entry.view, principal.metric)
    )
    assert (row.value, row.support, row.expected) == (
        principal.value,
        principal.support,
        principal.expected,
    )


def test_sorted_observations_are_the_published_values(result: RunResult) -> None:
    page = query_observations(
        result, ObservationQuery(view="texte", metric="cer", order="desc", limit=3)
    )
    values = [row.value for row in page.rows]
    assert values == sorted(values, reverse=True)
    published = {
        (d.document_id, d.pipeline): s.value
        for d in result.documents
        if d.view == "texte"
        for s in d.scores
        if s.metric == "cer"
    }
    for row in page.rows:
        assert row.value == published[(row.document, row.pipeline)]
        assert (row.view, row.metric) == ("texte", "cer")
    assert page.total == len(published)
    assert page.next_offset == 3


def test_pages_cover_every_row_once(result: RunResult) -> None:
    seen: list[tuple[str, str]] = []
    offset: int | None = 0
    while offset is not None:
        page = query_observations(
            result,
            ObservationQuery(
                view="texte", metric="cer", order="asc", limit=4, offset=offset
            ),
        )
        seen += [(r.document, r.pipeline) for r in page.rows]
        offset = page.next_offset
    assert len(seen) == len(set(seen)) == page.total


@pytest.mark.parametrize(
    ("query", "named"),
    [
        (ObservationQuery(view="textes"), "'textes'"),
        (ObservationQuery(metric="cerr"), "'cerr'"),
        (ObservationQuery(pipelines=("tesseractt",)), "tesseractt"),
        (ObservationQuery(documents=("absent",)), "absent"),
        (ObservationQuery(order="desc"), "métrique"),
    ],
)
def test_a_question_that_names_nothing_is_refused(
    result: RunResult, query: ObservationQuery, named: str
) -> None:
    with pytest.raises(RunQueryError, match=named):
        query_observations(result, query)


def test_a_document_detail_has_every_observation_and_outcome(
    result: RunResult,
) -> None:
    document = result.documents[0].document_id
    detail = document_detail(result, document)
    expected = sum(
        1
        for d in result.documents
        if d.document_id == document
        for s in d.scores
        if s.applicability != "not_in_view"
    )
    assert len(detail.observations) == expected
    assert set(detail.outcomes) == {
        u.pipeline for u in result.usage if u.document_id == document
    }
    with pytest.raises(RunQueryError, match="inconnu"):
        document_detail(result, "nope")


def test_the_query_writes_nothing(result: RunResult, tmp_path: Path) -> None:
    before = result.model_dump_json()
    run_overview(result)
    query_observations(result, ObservationQuery(metric="cer", order="asc"))
    assert result.model_dump_json() == before
