"""`cinoc query` et `GET /api/reports/{name}/query` : deux transports minces
d'une seule capacité, ``cinoc.app.run_query.answer`` (D-405)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cinoc.app import run
from cinoc.app.demo import demo_run_spec, write_demo_corpus
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.results import dump_run_result
from cinoc.app.run_query import ObservationQuery, answer
from cinoc.evaluation.result import RunResult
from cinoc.interfaces.cli import main
from cinoc.interfaces.web.app import create_app


@pytest.fixture(scope="module")
def result(tmp_path_factory: pytest.TempPathFactory) -> RunResult:
    root = tmp_path_factory.mktemp("demo")
    registry = ModuleRegistry()
    register_default_modules(registry)
    spec = demo_run_spec(write_demo_corpus(root))
    return run(spec, registry=registry, code_version="t", paths_root=root)


def test_the_cli_and_the_web_give_the_same_answer(
    result: RunResult, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Une capacité, trois transports (D-405) : `cinoc query --json` et
    `GET /api/reports/{name}/query` rendent la même réponse que `answer`."""
    dump_run_result(result, tmp_path / "run1.json")
    question = ObservationQuery(view="texte", metric="cer", order="desc", limit=5)
    expected = answer(result, question).model_dump(mode="json")

    code = main(
        [
            "query",
            str(tmp_path / "run1.json"),
            "--view=texte",
            "--metric=cer",
            "--order=desc",
            "--limit=5",
            "--json",
        ]
    )
    assert code == 0
    assert json.loads(capsys.readouterr().out) == expected

    client = TestClient(create_app(reports_dir=tmp_path))
    web = client.get(
        "/api/reports/run1/query",
        params={"view": "texte", "metric": "cer", "order": "desc", "limit": 5},
    )
    assert web.status_code == 200
    assert web.json() == expected
    refused = client.get("/api/reports/run1/query", params={"metric": "cerr"})
    assert refused.status_code == 400
    assert "cerr" in refused.json()["detail"]
    assert client.get("/api/reports/absent/query").status_code == 404


def test_the_cli_reads_the_overview_and_a_document(
    result: RunResult, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:

    path = tmp_path / "run.json"
    dump_run_result(result, path)
    assert main(["query", str(path)]) == 0
    overview = capsys.readouterr().out
    assert result.manifest.run_id in overview and "n notés" in overview
    document = result.documents[0].document_id
    assert main(["query", str(path), "--document", document]) == 0
    assert f"Document {document}" in capsys.readouterr().out
    assert main(["query", str(path), "--metric", "cerr"]) == 1
    assert "cerr" in capsys.readouterr().err
