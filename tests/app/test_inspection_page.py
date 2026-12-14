"""I7 (D-430) : la page d'une inspection, ses découpages dessinés sur l'image —
sans statut, rien n'est apparié ; ce que la page ne montre pas est dit."""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.app.inspection import InspectionError, load_inspection
from cinoc.app.inspection_page import (
    InspectionQuery,
    inspection_page,
    inspection_plan,
    inspection_summary,
)
from cinoc.evaluation.region_types import CATEGORIES
from tests.interfaces.test_inspection_review import _inspect

Image = pytest.importorskip("PIL.Image")


def _loaded(tmp_path: Path):  # type: ignore[no-untyped-def]
    inspection = load_inspection(_inspect(tmp_path))
    assert inspection is not None
    return inspection


def test_the_plan_draws_each_cut_without_any_status(tmp_path: Path) -> None:
    inspection = _loaded(tmp_path)
    plan = inspection_plan(inspection, "p1", InspectionQuery())
    assert plan.layers == ("entiere", "bandes")  # tous les découpages par défaut
    assert plan.available == ("entiere", "bandes")
    assert [b.layer for b in plan.boxes] == ["entiere", "bandes"]
    # La zone (10, 10, 90×40) d'une page 200×300, en fractions de la page.
    left, top, right, bottom = plan.boxes[0].box
    assert (left, right) == pytest.approx((0.05, 0.5), abs=1e-3)
    assert (top, bottom) == pytest.approx((10 / 300, 50 / 300), abs=1e-3)
    # Pas de statut : la clé est la catégorie de la zone, jamais un appariement.
    assert {b.key for b in plan.boxes} <= {*CATEGORIES, "untyped"}
    assert sum(e.count for e in plan.legend) == 2
    assert plan.notes == ()


def test_the_order_reading_numbers_the_zones(tmp_path: Path) -> None:
    inspection = _loaded(tmp_path)
    plan = inspection_plan(
        inspection, "p1", InspectionQuery(layers=("bandes",), reading="order")
    )
    assert [(b.layer, b.label) for b in plan.boxes] == [("bandes", "1")]
    assert [(e.layer, e.key) for e in plan.legend] == [("bandes", "bandes")]


def test_unknown_names_are_refused_by_name(tmp_path: Path) -> None:
    inspection = _loaded(tmp_path)
    with pytest.raises(InspectionError, match="document 'p9'"):
        inspection_plan(inspection, "p9", InspectionQuery())
    with pytest.raises(InspectionError, match="colonnes.*entiere"):
        inspection_plan(inspection, "p1", InspectionQuery(layers=("colonnes",)))


def test_what_the_page_does_not_show_is_said(tmp_path: Path) -> None:
    saved = _inspect(tmp_path)
    (tmp_path / "bandes" / "p2.layout.json").unlink()
    from cinoc.interfaces.cli import main

    assert (
        main(
            [
                "inspect",
                str(tmp_path / "pages"),
                "--layouts",
                f"entiere={tmp_path / 'entiere'}",
                "--layouts",
                f"bandes={tmp_path / 'bandes'}",
                "--output",
                str(tmp_path / "lot.html"),
                "--json",
                str(saved),
            ]
        )
        == 0
    )
    inspection = load_inspection(saved)
    assert inspection is not None
    plan = inspection_plan(inspection, "p2", InspectionQuery())
    assert plan.available == ("entiere",)
    assert [(n.view, n.detail.split(" —")[0]) for n in plan.notes] == [
        ("bandes", "découpage absent")
    ]
    with pytest.raises(InspectionError, match="bandes"):
        inspection_plan(inspection, "p2", InspectionQuery(layers=("bandes",)))


def test_the_page_is_drawn_on_its_image(tmp_path: Path) -> None:
    inspection = _loaded(tmp_path)
    drawn = inspection_page(
        inspection, "p1", InspectionQuery(layers=("entiere",)), max_px=300
    )
    assert drawn is not None and drawn.jpeg[:2] == b"\xff\xd8"
    from io import BytesIO

    with Image.open(BytesIO(drawn.jpeg)) as image:
        rgb = image.convert("RGB")
        # Le bord gauche de la zone est tracé ; le coin de la page reste blanc.
        assert rgb.getpixel((10, 30)) != (255, 255, 255)
        assert min(rgb.getpixel((190, 290))) > 240
    bare = inspection_page(inspection, "p1", InspectionQuery(layers=()), max_px=300)
    assert bare is not None and bare.plan.boxes == ()


def test_the_summary_names_what_an_agent_can_ask_for(tmp_path: Path) -> None:
    inspection = _loaded(tmp_path)
    summary = inspection_summary("lot", inspection)
    assert summary.name == "lot"
    assert summary.views == ("entiere", "bandes")
    assert summary.documents == ("p1", "p2")
    assert summary.notes == ()
