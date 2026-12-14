"""La page à calques (I6, D-429) : les zones de l'index dessinées sur l'image de la
page, colorées par statut, par catégorie ou numérotées dans l'ordre de lecture,
avec la légende de ce qui est dessiné."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from cinoc.app.error_index import ErrorIndexError
from cinoc.app.layered_page import LayerQuery, layer_plan, layered_page
from cinoc.app.structure_search import StructureQuery, search_structure
from cinoc.domain.run_spec import RunSpec
from tests.app.test_structure_index import _build, shaped  # noqa: F401

PIL = pytest.importorskip("PIL.Image")


def _image(root: Path, document: str) -> Path:
    return root / "corpus" / f"{document}.png"


def test_the_plan_draws_every_zone_of_the_asked_layers(
    shaped: tuple[Path, RunSpec],  # noqa: F811
) -> None:
    root, spec = shaped
    _build(root, spec)
    path = root / "run.json"
    plan = layer_plan(path, "p0", LayerQuery(layers=("truth", "qc_g0")))
    zones = search_structure(path, StructureQuery(documents=("p0",), limit=500)).rows
    assert len(plan.boxes) == len(zones)
    # La légende compte ce qui est dessiné, couche par couche, et rien d'autre.
    assert sum(entry.count for entry in plan.legend) == len(plan.boxes)
    assert {entry.layer for entry in plan.legend} == {"truth", "qc_g0"}
    output = {e.key for e in plan.legend if e.layer == "qc_g0"}
    assert output <= {
        "matched", "merge", "split", "merge_allowable", "split_allowable",
        "imprecise", "spurious",
    }  # fmt: skip
    # La même zone se colore du même statut que l'index lui donne.
    by_status = {e.key: e.color for e in plan.legend if e.layer == "qc_g0"}
    for box in plan.boxes:
        if box.layer == "qc_g0":
            assert box.color == by_status[box.key]
    ordered = layer_plan(path, "p1", LayerQuery(layers=("truth",), reading="order"))
    assert [b.label for b in ordered.boxes] == ["1", "2"]


def test_the_page_is_drawn_where_the_zones_are(
    shaped: tuple[Path, RunSpec],  # noqa: F811
) -> None:
    root, spec = shaped
    _build(root, spec)
    path = root / "run.json"
    drawn = layered_page(
        path, "p0", _image(root, "p0"), LayerQuery(layers=("qc_g0",)), max_px=1000
    )
    assert drawn is not None
    with PIL.open(io.BytesIO(drawn.jpeg)) as image:
        pixels = image.convert("RGB")
        assert pixels.size == (1000, 500)
        # La ligne parasite (550, 162) → (950, 196) : remplie, donc pas blanche ;
        # le bas de la page, sans zone, l'est resté.
        inside = pixels.getpixel((750, 180))
        outside = pixels.getpixel((500, 450))
    assert sum(inside) < 3 * 245 and sum(outside) > 3 * 245
    assert drawn.legend == layer_plan(path, "p0", LayerQuery(layers=("qc_g0",))).legend


def test_unknown_names_are_refused_and_a_missing_image_says_so(
    shaped: tuple[Path, RunSpec],  # noqa: F811
) -> None:
    root, spec = shaped
    _build(root, spec)
    path = root / "run.json"
    with pytest.raises(ErrorIndexError, match="couche"):
        layer_plan(path, "p0", LayerQuery(layers=("nope",)))
    with pytest.raises(ErrorIndexError, match="document"):
        layer_plan(path, "absent", LayerQuery(layers=("truth",)))
    missing = layered_page(
        path, "p0", root / "absent.png", LayerQuery(layers=("truth",)), max_px=500
    )
    assert missing is None
