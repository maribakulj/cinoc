"""La synthèse d'un run (D-441) : ce qu'on y lit d'abord, et ce que le run ne
montre pas, avec la raison."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from cinoc.app import run
from cinoc.app.analyses_demandees import TOUTES, appliquer_analyses
from cinoc.app.demo import demo_run_spec, write_demo_corpus
from cinoc.app.error_index import build_error_index
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.results import dump_run_result
from cinoc.app.resume import ResumeStore
from cinoc.evaluation.result import RunResult
from cinoc.interfaces.web.app import create_app
from cinoc.interfaces.web.routers._summary_page import _dots, _top, _with_image
from cinoc.reports.renderer import default_report_renderer


def _registry() -> ModuleRegistry:
    registry = ModuleRegistry()
    register_default_modules(registry)
    return registry


def _demo(
    folder: Path, *, analyses: str | None = None, index: bool = False
) -> RunResult:
    spec = appliquer_analyses(demo_run_spec(write_demo_corpus(folder)), analyses)
    store = ResumeStore(folder / "cache")
    result = run(
        spec,
        registry=_registry(),
        code_version="t",
        paths_root=folder,
        resume_store=store,
    )
    dump_run_result(result, folder / "demo.json")
    if index:
        build_error_index(
            folder / "demo.json",
            spec,
            resume_dir=folder / "cache",
            registry=_registry(),
            code_version="t",
            paths_root=folder,
        )
    return result


def _page(folder: Path, **params: str) -> str:
    client = TestClient(create_app(reports_dir=folder))
    answer = client.get("/reports/demo/summary", params=params)
    assert answer.status_code == 200
    return answer.text


def test_each_pipeline_shows_its_published_rate_and_its_pages(tmp_path: Path) -> None:
    _demo(tmp_path)
    page = _page(tmp_path)
    rows = re.findall(r'<th scope="row">(pero|tesseract)\s*</th>', page)
    # L'ordre est celui du tri global que le rapport publie déjà.
    assert rows == ["pero", "tesseract"]
    assert "1,45 %" in page and "2,90 %" in page
    assert "5 pages, de 0,0 % à 5,9 %" in page
    assert "10 lectures produites sur 10" in page
    # La pire page ouvre le lecteur, dans le même ordre ; sans image, pas de cadre.
    assert re.search(r'href="/reports/demo/document/folio_002\?[^"]*order=worst', page)
    assert "/reports/demo/image/" not in page


def test_the_thumbnail_appears_when_the_image_is_there(tmp_path: Path) -> None:
    (tmp_path / "in").mkdir()
    spec = demo_run_spec(write_demo_corpus(tmp_path / "in"))
    Image.new("RGB", (40, 40), "white").save(tmp_path / "in" / "folio_001.png")
    result = run(
        spec, registry=_registry(), code_version="t", paths_root=tmp_path / "in"
    )
    dump_run_result(result, tmp_path / "demo.json")
    documents = ["folio_001", "folio_002"]
    assert _with_image(result, documents, tmp_path / "in") == {"folio_001"}
    # Hors de la racine du run, l'image n'est pas servie : pas de cadre vide.
    (tmp_path / "ailleurs").mkdir()
    assert _with_image(result, documents, tmp_path / "ailleurs") == set()


def test_without_an_index_the_page_says_which_command_builds_it(
    tmp_path: Path,
) -> None:
    _demo(tmp_path)
    assert "cinoc errors build demo.json" in _page(tmp_path)


def test_the_confusions_come_from_the_index_and_open_it(tmp_path: Path) -> None:
    _demo(tmp_path, index=True)
    page = _page(tmp_path)
    assert "cinoc errors build" not in page
    links = re.findall(r'<li><a href="(/reports/demo/errors\?[^"]+)">', page)
    assert links
    opened = TestClient(create_app(reports_dir=tmp_path)).get(
        links[0].replace("&amp;", "&")
    )
    assert opened.status_code == 200 and "/reports/demo/document/" in opened.text


@pytest.mark.parametrize("analyses", [None, TOUTES])
def test_present_and_absent_are_what_the_report_shows(
    tmp_path: Path, analyses: str | None
) -> None:
    """La liste ne dérive pas du rapport : présente ici, la section y est."""
    result = _demo(tmp_path, analyses=analyses)
    report = default_report_renderer().render(result)
    for analysis in default_report_renderer().coverage(result):
        shown = f'id="r-{analysis.name}"' in report
        # Le profil d'une chaîne s'ouvre dans un panneau, sans ancre propre.
        assert shown == (analysis.absent is None), analysis.name


def test_an_absent_analysis_says_why(tmp_path: Path) -> None:
    fast = _demo(tmp_path)
    absent = {a.name: a.absent for a in default_report_renderer().coverage(fast)}
    assert absent["taxonomy"] == "fast"
    assert absent["structure"] == absent["ner"] == absent["correction"] == "undeclared"
    assert absent["applicability"] == "empty"
    page = _page(tmp_path)
    assert "Pas calculé : mode rapide" in page
    assert "--resume-dir &lt;cache&gt; --offline --analyses toutes" in page


def test_a_detailed_run_no_longer_blames_the_fast_mode(tmp_path: Path) -> None:
    result = _demo(tmp_path, analyses=TOUTES)
    reasons = {a.absent for a in default_report_renderer().coverage(result)}
    assert "fast" not in reasons
    page = _page(tmp_path)
    assert "mode rapide" not in page
    assert 'href="/reports/demo?lang=fr#r-taxonomy"' in page


def test_the_view_is_chosen_and_an_unknown_one_falls_back(tmp_path: Path) -> None:
    _demo(tmp_path)
    assert '<span aria-current="true">francais_medieval</span>' in _page(
        tmp_path, view="francais_medieval"
    )
    assert '<span aria-current="true">Texte</span>' in _page(tmp_path, view="inconnue")


def test_the_run_pages_share_their_tabs(tmp_path: Path) -> None:
    _demo(tmp_path)
    client = TestClient(create_app(reports_dir=tmp_path))
    for path, tab in (
        ("summary", "Synthèse"),
        ("pages", "Pages"),
        ("errors", "Erreurs"),
        ("document/folio_001", "Pages"),
    ):
        page = client.get(f"/reports/demo/{path}").text
        tabs = page.split('class="run-tabs"')[1].split("</nav>")[0]
        assert f'aria-current="page">{tab}</a>' in tabs
        assert 'href="/reports/demo?lang=fr"' in tabs
    assert 'href="/reports/demo/summary?lang=fr"' in client.get("/").text
    assert client.get("/reports/inconnu/summary").status_code == 404


def test_an_unreadable_run_says_so(tmp_path: Path) -> None:
    (tmp_path / "demo.json").write_text("{}", encoding="utf-8")
    assert "RunResult" in _page(tmp_path)


def test_the_scale_is_round_and_the_strip_stays_light() -> None:
    assert _top([0.319]) == pytest.approx(0.4)
    assert _top([0.08]) == pytest.approx(0.08)
    assert _top([1.7]) == pytest.approx(2.0)
    assert _top([]) > 0
    dots = _dots([k / 5000 for k in range(5000)], 1.0)
    assert len(dots) <= 961 and all(0 < opacity <= 0.9 for _, opacity in dots)
