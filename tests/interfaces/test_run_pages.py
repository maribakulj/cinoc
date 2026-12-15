"""Relire un run page par page (D-440) : la liste des pages, son ordre que suit
« Suivante », l'avis de chacune, et ce qui attend encore une personne."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cinoc.app.notebook import Evidence, NoteInput, Status, add_note, page_reviews
from cinoc.app.results import dump_run_result, load_run_result
from cinoc.app.run_pages import run_pages
from cinoc.domain.evaluation import EvaluationView
from cinoc.domain.run import RunManifest
from cinoc.evaluation.result import MetricScore, RunDocumentResult, RunResult
from cinoc.interfaces.web.app import create_app

_WHEN = datetime(2026, 12, 1, tzinfo=UTC)
#: Page → (taux de « a », taux de « b »).
RATES = {"p1": (0.1, 0.2), "p2": (0.5, 0.0), "p3": (None, None), "p4": (0.3, None)}


def _run(folder: Path) -> Path:
    result = RunResult(
        manifest=RunManifest(
            run_id="run",
            corpus_name="gazette",
            n_documents=len(RATES),
            code_version="1.0",
            started_at=_WHEN,
            completed_at=_WHEN,
            view_specs=(
                EvaluationView(
                    name="texte",
                    candidate_types=frozenset({"raw_text"}),
                    metric_names=("cer",),
                ),
            ),
        ),
        pipelines=(),
        documents=tuple(
            RunDocumentResult(
                document_id=document,
                pipeline=pipeline,
                view="texte",
                scores=(MetricScore(metric="cer", value=value),),
            )
            for document, rates in RATES.items()
            for pipeline, value in zip("ab", rates, strict=True)
        ),
    )
    path = folder / "run.json"
    dump_run_result(result, path)
    return path


def _note(path: Path, document: str, status: Status, line: int | None = None) -> None:
    note = NoteInput(author="r", document=document, status=status, line=line)
    add_note(path, note, author_kind="person")


def _documents(page: str) -> list[str]:
    return re.findall(r'<th scope="row"><a href="[^"]*">(\w+)</a>', page)


def test_worst_first_then_pages_without_a_value(tmp_path: Path) -> None:
    _run(tmp_path)
    client = TestClient(create_app(reports_dir=tmp_path))
    assert _documents(client.get("/reports/run/pages").text) == ["p1", "p2", "p3", "p4"]
    worst = client.get("/reports/run/pages", params={"order": "worst"}).text
    assert _documents(worst) == ["p2", "p4", "p1", "p3"]
    assert "50,0 %" in worst
    # « Suivante » suit la liste d'où l'on vient.
    page = client.get("/reports/run/document/p4", params={"order": "worst"}).text
    assert "2 sur 4" in page
    assert re.search(r'href="/reports/run/document/p2\?[^"]*" data-prev', page)
    assert re.search(r'href="/reports/run/document/p1\?[^"]*" data-next', page)


def test_a_document_without_index_still_shows_its_image_and_its_review(
    tmp_path: Path,
) -> None:
    path = _run(tmp_path)
    _note(path, "p1", "vt_suspecte")
    page = TestClient(create_app(reports_dir=tmp_path)).get("/reports/run/document/p1")
    assert page.status_code == 200
    assert "/reports/run/facsimile/p1" in page.text
    assert "VT suspecte</span>" in page.text
    assert "cinoc errors build" in page.text


def test_an_unknown_document_is_said_not_drawn(tmp_path: Path) -> None:
    _run(tmp_path)
    page = TestClient(create_app(reports_dir=tmp_path)).get("/reports/run/document/p9")
    assert "p9" in page.text and "<figure" not in page.text


def test_what_still_waits_for_a_person(tmp_path: Path) -> None:
    path = _run(tmp_path)
    _note(path, "p1", "vt_suspecte")
    _note(path, "p1", "vt_fausse")  # tranché : plus rien n'attend
    _note(path, "p2", "confirme")
    _note(path, "p2", "a_voir", line=3)  # la page est jugée, une ligne attend
    finding = NoteInput(
        author="agent",
        document="p4",
        text="VT douteuse",
        status="vt_suspecte",
        evidence=(Evidence(document="p4"),),
    )
    number = add_note(path, finding, author_kind="agent").id
    reviews = page_reviews(path)
    assert {d: (r.status, r.pending) for d, r in reviews.items()} == {
        "p1": ("vt_fausse", 0),
        "p2": ("confirme", 1),
        "p4": ("vt_suspecte", 1),
    }
    client = TestClient(create_app(reports_dir=tmp_path))
    listed = client.get("/reports/run/pages", params={"pending": "1"}).text
    assert _documents(listed) == ["p2", "p4"]
    assert "/reports/run/pages?pending=1" in client.get("/").text
    verdict = NoteInput(author="r", document="p4", answers=number, verdict="juste")
    add_note(path, verdict, author_kind="person")
    assert page_reviews(path)["p4"].pending == 0


def test_notes_on_a_replaced_result_do_not_count(tmp_path: Path) -> None:
    path = _run(tmp_path)
    _note(path, "p1", "a_voir")
    path.write_text(path.read_text("utf-8") + "\n", "utf-8")
    assert page_reviews(path) == {}


@pytest.mark.parametrize("view", [None, "inconnue"])
def test_an_unknown_view_falls_back_to_the_first_with_a_rate(
    tmp_path: Path, view: str | None
) -> None:
    listed = run_pages(load_run_result(_run(tmp_path)), {}, view=view)
    assert (listed.view, listed.metric) == ("texte", "cer")
    assert listed.pipelines == ("a", "b")
    assert listed.around("p1") == (1, None, "p2")
