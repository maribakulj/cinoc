"""Les faces de D-443 : `cinoc errors rates|judge`, la page « Taux par type », le CSV et
les avis par lot rendent ce que rendent les fonctions de la couche 6."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from cinoc.app import run
from cinoc.app.demo import demo_run_spec, write_demo_corpus
from cinoc.app.error_rates import RatesQuery, error_rates
from cinoc.app.error_search import OccurrenceQuery, occurrences_csv
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.notebook import list_notes
from cinoc.app.results import dump_run_result
from cinoc.app.resume import ResumeStore
from cinoc.interfaces.cli import main
from cinoc.interfaces.web.app import create_app

CSRF = {"X-Cinoc-CSRF": "1"}


@pytest.fixture
def demo(tmp_path: Path) -> Path:
    spec = demo_run_spec(write_demo_corpus(tmp_path))
    config = tmp_path / "config.yaml"
    config.write_text(yaml.safe_dump(spec.model_dump(mode="json")), encoding="utf-8")
    registry = ModuleRegistry()
    register_default_modules(registry)
    store = ResumeStore(tmp_path / "cache")
    result = run(
        spec,
        registry=registry,
        code_version="t",
        paths_root=tmp_path,
        resume_store=store,
    )
    dump_run_result(result, tmp_path / "demo.json")
    build = ["errors", "build", str(tmp_path / "demo.json"), "--spec", str(config)]
    assert main([*build, "--resume-dir", str(tmp_path / "cache")]) == 0
    return tmp_path


def test_rates_and_judge_from_the_command_line(
    demo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = str(demo / "demo.json")
    capsys.readouterr()
    asked = ["errors", "rates", path, "--view", "texte"]
    assert main([*asked, "--without-nature", "convention", "--json"]) == 0
    query = RatesQuery(view="texte", without_natures=("convention",))
    expected = error_rates(demo / "demo.json", query)
    assert json.loads(capsys.readouterr().out) == expected.model_dump(mode="json")
    assert main([*asked, "--without-type", "diacritic"]) == 0
    said = capsys.readouterr().out
    assert "diacritic (error)" in said and "écartée(s)" in said
    assert "pas un score publié" in said
    judge = ["errors", "judge", path, "--status", "tolerable"]
    assert main([*judge, "--view", "texte", "--type", "u_v"]) == 0
    assert "2 occurrence(s) jugée(s)" in capsys.readouterr().out
    assert {n.status for n in list_notes(demo / "demo.json")} == {"tolerable"}
    assert main(judge) == 1
    assert "aucun filtre" in capsys.readouterr().err
    out = demo / "selection.csv"
    assert main(["errors", "search", path, "--nature", "error", "--csv", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == occurrences_csv(
        demo / "demo.json", OccurrenceQuery(natures=("error",))
    )


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_rates_page_recomputes_without_a_script(demo: Path, lang: str) -> None:
    client = TestClient(create_app(reports_dir=demo))
    page = client.get("/reports/demo/error-rates", params={"lang": lang})
    assert page.status_code == 200 and 'name="without_type"' in page.text
    reduced = client.get(
        "/reports/demo/error-rates",
        params={"lang": lang, "view": "texte", "without_type": ["u_v", "diacritic"]},
    ).text
    assert reduced.count(" checked") == 2 and "rates-out" in reduced
    link = re.search(r'href="(/reports/demo/errors\?[^"]+error_type=[^"]+)"', reduced)
    assert link is not None
    assert '<del class="err-ref">' in client.get(link[1].replace("&amp;", "&")).text
    served = client.get(
        "/api/reports/demo/error-rates", params={"without_nature": "convention"}
    )
    expected = error_rates(
        demo / "demo.json", RatesQuery(without_natures=("convention",))
    )
    assert served.json() == expected.model_dump(mode="json")
    wrong = client.get("/api/reports/demo/error-rates", params={"view": "textes"})
    assert wrong.status_code == 400
    assert client.get("/reports/absent/error-rates").status_code == 404


def test_the_errors_page_offers_its_csv_and_judges_by_lot(demo: Path) -> None:
    client = TestClient(create_app(reports_dir=demo))
    shown = client.get(
        "/reports/demo/errors", params={"view": "texte", "nature": "error"}
    ).text
    href = re.search(r'href="(/reports/demo/errors\.csv\?[^"]+)"', shown)
    assert href is not None
    sent = client.get(href[1].replace("&amp;", "&"))
    assert sent.headers["content-type"].startswith("text/csv")
    assert sent.text == occurrences_csv(
        demo / "demo.json", OccurrenceQuery(view="texte", natures=("error",))
    )
    places = [json.loads(p) for p in re.findall(r"data-place='([^']+)'", shown)]
    assert len(places) == 2
    body = {"status": "vt_fausse", "author": "Ada", "places": places}
    endpoint = "/api/reports/demo/judgements"
    assert client.post(endpoint, json=body).status_code == 403
    assert client.post(endpoint, json=body, headers=CSRF).json() == {"judged": 2}
    again = client.get("/reports/demo/errors", params={"view": "texte"}).text
    assert again.count("<td>VT fausse</td>") == 2
    for judged, shown_rows in (("none", 3), ("vt_fausse", 2), ("tolerable", 0)):
        sorted_page = client.get(
            "/reports/demo/errors", params={"view": "texte", "judged": judged}
        ).text
        assert sorted_page.count("data-place=") == shown_rows
    lost = {**body, "places": [{**places[0], "rank": 99}]}
    assert client.post(endpoint, json=lost, headers=CSRF).status_code == 422


def test_a_public_visitor_reads_but_does_not_judge(
    demo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = TestClient(create_app(reports_dir=demo, public_mode=True))
    page = client.get("/reports/demo/errors", params={"view": "texte"}).text
    assert "judge-form" not in page and "data-place" not in page
    place = {"view": "texte", "pipeline": "x", "document": "d", "rank": 0}
    body = {"status": "vt_fausse", "author": "Ada", "places": [place]}
    sent = client.post("/api/reports/demo/judgements", json=body, headers=CSRF)
    assert sent.status_code == 403
