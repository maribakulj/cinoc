"""``cinoc inspect`` (D-419) : des découpages dessinés sans vérité terrain."""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    Region,
)
from cinoc.interfaces.cli import main

Image = pytest.importorskip("PIL.Image")


def _layout(width: int = 200, height: int = 300, text: str = "Un <titre>") -> str:
    def region(rid: str, kind: str, y: int, *lines: str) -> Region:
        return Region(
            id=rid,
            region_type=kind,
            geometry=Geometry(bbox=BBox(x=10, y=y, width=100, height=40)),
            lines=tuple(Line(text=line) for line in lines),
        )

    page = LayoutPage(
        width=width,
        height=height,
        regions=(region("a", "heading", 10, text), region("b", "text", 60, "corps")),
        reading_order=("a", "b"),
    )
    return CanonicalLayout(pages=(page,)).model_dump_json()


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    for name in ("p1", "p2"):
        Image.new("RGB", (200, 300), "white").save(tmp_path / f"{name}.png")
    for view in ("entiere", "bandes"):
        (tmp_path / view).mkdir()
        (tmp_path / view / "p1.layout.json").write_text(_layout(), encoding="utf-8")
    return tmp_path


def _run(folder: Path, *layouts: str) -> tuple[int, str]:
    out = folder / "vue.html"
    args = [a for v in layouts for a in ("--layouts", v)]
    code = main(["inspect", str(folder), *args, "--output", str(out)])
    return code, out.read_text(encoding="utf-8") if out.exists() else ""


def test_layouts_are_drawn_without_truth_nor_errors(folder: Path) -> None:
    code, html = _run(
        folder, f"entiere={folder / 'entiere'}", f"bandes={folder / 'bandes'}"
    )
    assert code == 0
    assert 'class="dd-fac-top seg-view" data-mode="types"' in html
    assert '<g class="seg-layer seg-p1" data-layer="entiere">' in html
    assert '<g class="seg-layer " data-layer="bandes" display="none">' in html
    assert 'class="c-title">' in html and "« Un &lt;titre&gt; »" in html
    body = html.split("<body", 1)[1].split("<script", 1)[0]
    assert "Vérité terrain" not in body and 'data-seg-mode="errors"' not in body
    assert '<image href="data:image/jpeg;base64,' in body


def test_a_missing_layout_is_said(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (folder / "bandes" / "p2.layout.json").write_text(_layout(300, 200), "utf-8")
    code, html = _run(
        folder, f"entiere={folder / 'entiere'}", f"bandes={folder / 'bandes'}"
    )
    said = capsys.readouterr().out
    assert code == 0
    assert "p2, entiere : découpage absent — aucun fichier" in said
    assert "p2, bandes : découpage absent — proportions 300×200, image 200×300" in said
    assert html.count("découpage absent") == 2


def test_a_zone_without_position_is_counted(folder: Path) -> None:
    path = folder / "entiere" / "p1.layout.json"
    layout = CanonicalLayout.model_validate_json(path.read_text("utf-8"))
    page = layout.pages[0]
    lost = page.regions[1].model_copy(update={"geometry": None})
    page = page.model_copy(update={"regions": (page.regions[0], lost)})
    path.write_text(CanonicalLayout(pages=(page,)).model_dump_json(), "utf-8")
    _, html = _run(folder, f"entiere={folder / 'entiere'}")
    assert "<code>entiere</code> : 1 zones" in html
    assert "1 zone(s) sans position, non dessinée(s)" in html


@pytest.mark.parametrize(
    "layouts",
    [["sans-dossier"], ["truth=."], ["a=.", "a=."], ["a=/nulle/part"]],
)
def test_an_unusable_request_is_refused(folder: Path, layouts: list[str]) -> None:
    code, html = _run(folder, *layouts)
    assert code == 1 and html == ""


def test_same_inputs_same_bytes(folder: Path) -> None:
    view = f"entiere={folder / 'entiere'}"
    assert _run(folder, view) == _run(folder, view)
