"""I6 (D-429) : la page Document dessine les couches de structure d'un run servi —
la route ``/reports/{name}/layers/{document}`` rend l'image, la page sa légende."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cinoc.app.layered_page import LayerQuery, layer_plan
from cinoc.domain.run_spec import RunSpec
from cinoc.interfaces.web.app import create_app
from tests.app.test_structure_index import _build, shaped  # noqa: F401

pytest.importorskip("PIL.Image")


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_document_page_shows_the_layers_the_index_holds(
    shaped: tuple[Path, RunSpec], lang: str  # noqa: F811
) -> None:
    root, spec = shaped
    _build(root, spec)
    client = TestClient(create_app(reports_dir=root))
    page = client.get("/reports/run/document/p0", params={"lang": lang})
    assert page.status_code == 200
    assert "/reports/run/layers/p0?" in page.text
    plan = layer_plan(root / "run.json", "p0", LayerQuery(layers=("truth", "qc_g0")))
    for entry in plan.legend:
        assert entry.key in page.text
    other = client.get(
        "/reports/run/document/p0", params={"lang": lang, "reading": "order"}
    )
    assert "reading=order" in other.text


def test_the_layers_route_draws_and_refuses_by_name(
    shaped: tuple[Path, RunSpec],  # noqa: F811
) -> None:
    root, spec = shaped
    _build(root, spec)
    client = TestClient(create_app(reports_dir=root))
    drawn = client.get(
        "/reports/run/layers/p0",
        params={"layers": ["truth", "qc_g0"], "reading": "category"},
    )
    assert drawn.status_code == 200 and drawn.headers["content-type"] == "image/jpeg"
    assert drawn.content[:2] == b"\xff\xd8"
    unknown = client.get("/reports/run/layers/p0", params={"layers": ["nope"]})
    assert unknown.status_code == 404 and "couche" in unknown.json()["detail"]
    outside = client.get("/reports/..%2Fx/layers/p0", params={"layers": ["truth"]})
    assert outside.status_code == 404
