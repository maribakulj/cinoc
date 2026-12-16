"""`cinoc errors build|search` et `GET /api/reports/{name}/errors` : deux
transports minces de ``cinoc.app.error_index`` (D-406)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from cinoc.app import run
from cinoc.app.demo import demo_run_spec, write_demo_corpus
from cinoc.app.error_search import OccurrenceQuery, search_occurrences
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.results import dump_run_result
from cinoc.app.resume import ResumeStore
from cinoc.interfaces.cli import main
from cinoc.interfaces.web.app import create_app


@pytest.fixture
def demo(tmp_path: Path) -> Path:
    """Un run de démonstration : sa spec en YAML, son cache, son ``RunResult``."""
    spec = demo_run_spec(write_demo_corpus(tmp_path))
    (tmp_path / "config.yaml").write_text(
        yaml.safe_dump(spec.model_dump(mode="json")), encoding="utf-8"
    )
    registry = ModuleRegistry()
    register_default_modules(registry)
    result = run(
        spec,
        registry=registry,
        code_version="t",
        paths_root=tmp_path,
        resume_store=ResumeStore(tmp_path / "cache"),
    )
    dump_run_result(result, tmp_path / "demo.json")
    return tmp_path


def _build(root: Path) -> int:
    return main(
        [
            "errors",
            "build",
            str(root / "demo.json"),
            "--spec",
            str(root / "config.yaml"),
            "--resume-dir",
            str(root / "cache"),
        ]
    )


def test_build_then_search_from_the_command_line(
    demo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _build(demo) == 0
    assert "Index écrit : demo.errors.sqlite" in capsys.readouterr().out
    assert (demo / "demo.errors.sqlite").is_file()
    path = str(demo / "demo.json")
    assert main(["errors", "search", path, "--view", "texte", "--json"]) == 0
    expected = search_occurrences(demo / "demo.json", OccurrenceQuery(view="texte"))
    assert json.loads(capsys.readouterr().out) == expected.model_dump(mode="json")
    assert main(["errors", "search", path, "--group-by", "confusion"]) == 0
    assert "groupes par confusion" in capsys.readouterr().out
    assert main(["errors", "search", path, "--tolerated"]) == 0
    assert "différences tolérées (hors compte)" in capsys.readouterr().out
    assert main(["errors", "search", path, "--view", "textes"]) == 1
    assert "'textes'" in capsys.readouterr().err


def test_search_without_an_index_says_how_to_build_it(
    demo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["errors", "search", str(demo / "demo.json")]) == 1
    assert "cinoc errors build" in capsys.readouterr().err


def test_the_web_serves_the_same_index(demo: Path) -> None:
    client = TestClient(create_app(reports_dir=demo))
    assert client.get("/api/reports/demo/errors").status_code == 404
    assert _build(demo) == 0
    reply = client.get("/api/reports/demo/errors", params={"view": "texte"})
    assert reply.status_code == 200
    expected = search_occurrences(demo / "demo.json", OccurrenceQuery(view="texte"))
    assert reply.json() == expected.model_dump(mode="json")
    grouped = client.get(
        "/api/reports/demo/errors", params={"view": "texte", "group_by": "kind"}
    )
    assert grouped.status_code == 200 and grouped.json()["by"] == "kind"
    refused = client.get("/api/reports/demo/errors", params={"view": "textes"})
    assert refused.status_code == 400


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_errors_page_says_how_to_build_a_missing_index(
    demo: Path, lang: str
) -> None:
    client = TestClient(create_app(reports_dir=demo))
    assert "/reports/demo/errors" not in client.get("/", params={"lang": lang}).text
    page = client.get("/reports/demo/errors", params={"lang": lang})
    assert page.status_code == 200
    assert "cinoc errors build demo.json" in page.text


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_errors_page_reads_the_same_index(demo: Path, lang: str) -> None:
    """La page (D-408) lit ce que lisent la CLI et la route : mêmes lignes,
    mêmes groupes, les tolérées à part avec leur règle."""
    assert _build(demo) == 0
    client = TestClient(create_app(reports_dir=demo))
    assert "/reports/demo/errors" in client.get("/", params={"lang": lang}).text
    expected = search_occurrences(demo / "demo.json", OccurrenceQuery(view="texte"))
    page = client.get("/reports/demo/errors", params={"lang": lang, "view": "texte"})
    assert page.status_code == 200
    assert page.text.count('<del class="err-ref">') == len(expected.rows) > 0
    tolerated = search_occurrences(
        demo / "demo.json", OccurrenceQuery(tolerated=True)
    )
    folded = client.get(
        "/reports/demo/errors", params={"lang": lang, "tolerated": "1"}
    ).text
    assert folded.count('<del class="err-ref">') == len(tolerated.rows) > 0
    assert all(row.rule and row.rule in folded for row in tolerated.rows)
    grouped = client.get(
        "/reports/demo/errors",
        params={"lang": lang, "view": "texte", "group_by": "confusion"},
    ).text
    links = re.findall(r'href="(/reports/demo/errors\?[^"]+)"', grouped)
    drill = [link for link in links if "reference=" in link]
    assert drill, "chaque groupe ouvre ses occurrences"
    opened = client.get(drill[0].replace("&amp;", "&"))
    assert opened.status_code == 200 and '<del class="err-ref">' in opened.text
    refused = client.get("/reports/demo/errors", params={"view": "textes"})
    assert refused.status_code == 200
    assert 'class="errors-filters"' not in refused.text and "textes" in refused.text


def test_the_errors_page_refuses_a_name_outside_the_reports(demo: Path) -> None:
    client = TestClient(create_app(reports_dir=demo))
    assert client.get("/reports/..%2Fdemo/errors").status_code == 404
