"""Pages « Runs » et « Comparaison » (D-439) : ce que la liste dit d'un run, la
recherche, deux runs côte à côte, le run en cours — et ce qu'un visiteur d'une
instance publique n'en voit pas."""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.templating import Jinja2Templates
from fastapi.testclient import TestClient

from cinoc.adapters.storage.history_store import HistoryStore
from cinoc.adapters.storage.job_store import Job, JobState
from cinoc.app.results import dump_run_result
from cinoc.domain.run import RunManifest
from cinoc.evaluation.result import MetricScore, PipelineResult, RunResult
from cinoc.interfaces.web.app import _TEMPLATES_DIR, create_app
from cinoc.interfaces.web.routers._runs_page import RunSummaries
from cinoc.interfaces.web.routers.home import build_home_router
from cinoc.interfaces.web.security.csrf import CSRF_HEADER

#: (chaîne, CER, pages notées) d'un run de dix pages.
Chain = tuple[str, float | None, int]


def _write(
    folder: Path,
    name: str,
    chains: tuple[Chain, ...],
    *,
    corpus: str = "gazette",
    day: int = 1,
    extra_view: bool = False,
) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    when = datetime(2026, 12, day, tzinfo=UTC)
    pipelines = [
        PipelineResult(
            line_outcomes_status=None,
            pipeline=chain,
            view="texte",
            conditional_aggregate=(
                MetricScore(metric="cer", value=cer, support=done, expected=10),
            ),
        )
        for chain, cer, done in chains
    ]
    if extra_view:
        pipelines.append(
            PipelineResult(
                line_outcomes_status=None,
                pipeline=chains[0][0],
                view="structure",
                conditional_aggregate=(
                    MetricScore(metric="region_cer", support=0, expected=0),
                ),
            )
        )
    manifest = RunManifest(
        run_id=name,
        corpus_name=corpus,
        n_documents=10,
        code_version="1.0",
        started_at=when,
        completed_at=when,
    )
    dump_run_result(
        RunResult(manifest=manifest, pipelines=tuple(pipelines)),
        folder / f"{name}.json",
    )


def _client(tmp_path: Path, *, public: bool = False) -> TestClient:
    return TestClient(
        create_app(
            reports_dir=tmp_path / "r",
            uploads_dir=tmp_path / "u",
            data_dir=tmp_path / "d",
            rate_limit=1000,
            public_mode=public,
        )
    )


def _row(page: str, href: str) -> str:
    """La ligne du tableau dont le lien est ``href``, sans balises."""
    row = next(r for r in page.split("<tr>") if href in r).split("</tr>")[0]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", row))


def test_a_run_says_its_corpus_chains_pages_and_cer_range(tmp_path: Path) -> None:
    _write(tmp_path / "r", "essai", (("tesseract", 0.0584, 10), ("vlm", 0.0341, 10)))
    row = _row(_client(tmp_path).get("/").text, 'href="/reports/essai/summary?')
    assert "gazette" in row and "tesseract / vlm" in row
    assert "3,4 % – 5,8 %" in row
    assert "Terminé" in row
    page = _client(tmp_path).get("/?lang=en").text
    english = _row(page, 'href="/reports/essai/summary?')
    assert "3.4 % – 5.8 %" in english


def test_what_a_finished_run_lacks_is_said(tmp_path: Path) -> None:
    _write(tmp_path / "r", "essai", (("vlm", 0.56, 3),), extra_view=True)
    row = _row(_client(tmp_path).get("/").text, 'href="/reports/essai/summary?')
    assert "vlm : 3 pages notées sur 10" in row
    assert "Vue « structure » sans mesure" in row
    assert "Terminé" not in row


def test_a_generated_name_gives_way_to_the_corpus(tmp_path: Path) -> None:
    _write(tmp_path / "r", "web-0123456789ab", (("tesseract", 0.1, 10),))
    page = _client(tmp_path).get("/").text
    href = r"/reports/web-0123456789ab/summary\?lang=fr"
    assert re.search(rf'href="{href}">gazette<', page)
    # Deux runs du même corpus resteraient sans cela indiscernables.
    assert '<div class="run-chains">web-0123456789ab</div>' in page


def test_an_unreadable_run_stays_listed_without_a_link(tmp_path: Path) -> None:
    _write(tmp_path / "r", "bon", (("tesseract", 0.1, 10),))
    (tmp_path / "r" / "casse.json").write_text('{"schema_version": 1}', "utf-8")
    page = _client(tmp_path).get("/").text
    assert "Fichier illisible" in page
    assert 'href="/reports/casse' not in page
    assert 'value="casse"' not in page
    assert 'href="/reports/bon/summary?lang=fr"' in page


def test_newest_first_and_every_searched_word_must_match(tmp_path: Path) -> None:
    _write(tmp_path / "r", "ancien", (("tesseract", 0.1, 10),), day=1)
    _write(tmp_path / "r", "neuf", (("vlm", 0.1, 10),), day=2)
    client = _client(tmp_path)
    page = client.get("/").text
    assert page.index("/reports/neuf/summary?") < page.index("/reports/ancien/summary?")
    found = client.get("/", params={"q": "GAZETTE vlm"}).text
    assert "/reports/neuf/summary?" in found and "/reports/ancien/summary?" not in found
    nothing = client.get("/", params={"q": "<b>kraken"}).text
    assert "Aucun run ne correspond à « &lt;b&gt;kraken »" in nothing


def test_a_summary_is_reread_only_when_its_file_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "r"
    _write(folder, "a", (("tesseract", 0.1, 10),))
    reads: list[str] = []
    summaries = RunSummaries(folder)
    original = RunSummaries._read

    def counted(self: RunSummaries, name: str) -> object:
        reads.append(name)
        return original(self, name)

    monkeypatch.setattr(RunSummaries, "_read", counted)
    summaries.all()
    summaries.all()
    assert reads == ["a"]
    _write(folder, "a", (("tesseract", 0.1, 10), ("vlm", 0.2, 10)))
    assert summaries.all()[0].pipelines == ("tesseract", "vlm")
    (folder / "a.json").unlink()
    assert summaries.all() == []


def test_two_runs_side_by_side_oldest_first(tmp_path: Path) -> None:
    _write(tmp_path / "r", "apres", (("tesseract", 0.05, 10), ("vlm", 0.2, 4)), day=2)
    _write(tmp_path / "r", "avant", (("tesseract", 0.06, 10),), day=1)
    page = _client(tmp_path).get("/compare?run=apres&run=avant").text
    assert page.index("/reports/avant/summary?") < page.index("/reports/apres/summary?")
    headline = page[: page.index("<details")]
    cells = re.findall(r'<td class="num">(.*?)</td>', headline)
    assert cells == ["6,00 %", "5,00 %", "<strong>−1,00</strong>", "10/10", "10/10"]
    # Une chaîne d'un seul côté n'a pas d'écart : elle n'est que dans le détail.
    assert "vlm" not in headline and "vlm" in page


def test_different_corpora_are_named_before_any_gap(tmp_path: Path) -> None:
    """Deux runs sans identité de corpus publiée : la page le dit avant le tableau,
    dans les mots de ``cinoc compare``."""
    _write(tmp_path / "r", "a", (("tesseract", 0.1, 10),), day=1)
    _write(tmp_path / "r", "b", (("tesseract", 0.2, 10),), corpus="registre", day=2)
    page = _client(tmp_path).get("/compare?run=a&run=b").text
    assert page.index("identité de son corpus") < page.index("<table")


@pytest.mark.parametrize(
    "query", ["", "?run=a", "?run=a&run=a", "?run=a&run=b&run=c", "?run=a&run=absent",
              "?run=a&run=..%2f..%2fetc%2fpasswd"],
)
def test_anything_but_two_known_runs_is_refused_in_words(
    tmp_path: Path, query: str
) -> None:
    for name in "abc":
        _write(tmp_path / "r", name, (("tesseract", 0.1, 10),))
    response = _client(tmp_path).get(f"/compare{query}")
    assert response.status_code == 200
    assert "<table" not in response.text
    assert re.search("Coche deux runs|Un des deux runs n", response.text)


def _job(state: JobState, when: str, **fields: object) -> Job:
    return Job(
        id=f"job-{when}", state=state, created_at=when, updated_at=when, **fields
    )


def _home(tmp_path: Path, jobs: tuple[Job, ...], *, public: bool = False) -> str:
    app = FastAPI()
    app.include_router(
        build_home_router(
            tmp_path / "r",
            Jinja2Templates(directory=_TEMPLATES_DIR),
            statuses=tuple,
            third_party=tuple,
            history_store=HistoryStore(tmp_path / "h.db"),
            public_mode=public,
            jobs=lambda: jobs,
        )
    )
    return TestClient(app).get("/").text


def test_the_running_job_is_shown_with_its_progress(tmp_path: Path) -> None:
    running = _job(JobState.RUNNING, "2", done=3, total=10)
    page = _home(tmp_path, (running, _job(JobState.FAILED, "1", error="panne")))
    assert 'data-job="job-2"' in page and "3 unités sur 10" in page
    assert 'href="/?lang=fr">3/10<' in page  # le rappel du menu, sur toute page
    assert "panne" not in page  # un run est reparti : l'échec d'avant n'est plus dit


def test_a_run_without_a_known_total_is_still_said_running(tmp_path: Path) -> None:
    page = _home(tmp_path, (_job(JobState.RUNNING, "2"),))
    assert 'href="/?lang=fr">En cours<' in page


def test_the_last_run_is_shown_only_if_it_gave_no_report(tmp_path: Path) -> None:
    failed = _job(JobState.FAILED, "1", error="panne simulée")
    page = _home(tmp_path, (failed,))
    assert "Échoué" in page and "panne simulée" in page and "data-job-stop" not in page
    done = _job(JobState.DONE, "2", report_name="essai")
    assert "data-job=" not in _home(tmp_path, (done, failed))


def test_a_public_instance_shows_no_job(tmp_path: Path) -> None:
    """L'identifiant d'un job suffit à l'arrêter : un visiteur ne reçoit pas celui
    d'un autre, ni l'avancement de son run."""
    running = _job(JobState.RUNNING, "2", done=3, total=10)
    page = _home(tmp_path, (running,), public=True)
    assert "job-2" not in page and "3/10" not in page and "Tâche active" not in page


def test_create_app_gives_the_page_its_launched_jobs(tmp_path: Path) -> None:
    """Le câblage réel : un run lancé, fini, est dans la liste sous son corpus."""
    client = _client(tmp_path)
    job_id = client.post("/api/runs", headers={CSRF_HEADER: "1"}).json()["job_id"]
    deadline = time.time() + 30
    while (job := client.get(f"/api/runs/{job_id}").json())["state"] != "done":
        assert job["state"] in {"pending", "running"}
        assert time.time() < deadline
        time.sleep(0.02)
    href = f'/reports/{job["report_name"]}/summary?lang=fr'
    assert f'{href}">demo<' in client.get("/").text
