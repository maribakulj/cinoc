"""I7 (D-430) : un agent regarde les inspections par MCP — leur liste, la page d'un
document et ses découpages dessinés (sans statut : rien n'est apparié) — et écrit
ses constats au carnet de l'inspection, avec les statuts d'agent seulement ; une
personne les relit sur la page web, où ils se disent constats d'agent."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("mcp")
pytest.importorskip("PIL")

from fastapi.testclient import TestClient  # noqa: E402
from mcp.types import ImageContent  # noqa: E402

from cinoc.app.notebook import list_notes  # noqa: E402
from cinoc.interfaces.mcp_server import READ_TOOLS  # noqa: E402
from cinoc.interfaces.web.app import create_app  # noqa: E402
from tests.interfaces.test_inspection_review import _inspect  # noqa: E402
from tests.interfaces.test_mcp_server import _json, _session  # noqa: E402

FINDING = {
    "inspection": "lot",
    "document": "p1",
    "view": "bandes",
    "text": "la zone coupe la colonne en deux",
    "evidence": [{"document": "p1", "view": "bandes"}],
    "status": "a_resegmenter",
    "agent": "vlm-relecteur",
}


def test_an_agent_lists_and_looks_at_inspections(tmp_path: Path) -> None:
    saved = _inspect(tmp_path)
    root = tmp_path / "rapports"
    assert {"inspections_list", "inspection_image"} <= set(READ_TOOLS)
    _, listed, drawn, bare, unknown = _session(
        root,
        [
            ("inspections_list", {}),
            ("inspection_image", {"name": "lot", "document": "p1",
                                  "layers": ["bandes"], "reading": "order"}),
            ("inspection_image", {"name": "lot", "document": "p2", "layers": []}),
            ("inspection_image", {"name": "lot", "document": "p9"}),
        ],
    )  # fmt: skip
    (entry,) = _json(listed)
    assert entry["name"] == "lot" and entry["documents"] == ["p1", "p2"]
    assert entry["views"] == ["entiere", "bandes"]
    assert not drawn.isError
    image, plan = drawn.content
    assert isinstance(image, ImageContent) and image.mimeType == "image/jpeg"
    assert '"boxes"' not in plan.text and '"status"' not in plan.text
    assert '"legend"' in plan.text and '"bandes"' in plan.text
    assert not bare.isError and isinstance(bare.content[0], ImageContent)
    assert unknown.isError and "p9" in unknown.content[0].text
    assert saved.is_file()


def test_an_agent_finding_goes_to_the_inspection_notebook(tmp_path: Path) -> None:
    saved = _inspect(tmp_path)
    root = tmp_path / "rapports"
    tolerable = {**FINDING, "status": "tolerable"}
    person_only = {**FINDING, "status": "decoupage_bon"}
    both = {**FINDING, "run": "lot"}
    neither = {k: v for k, v in FINDING.items() if k != "inspection"}
    _, written, read, refused, schema, twice, none = _session(
        root,
        [
            ("note_add", FINDING),
            ("notes_list", {"inspection": "lot"}),
            ("note_add", tolerable),
            ("note_add", person_only),
            ("note_add", both),
            ("note_add", neither),
        ],
    )
    # Une note a un champ ``result`` (l'empreinte du fichier noté) : la lire
    # telle quelle, sans l'enveloppe ``result`` des réponses non structurées.
    assert not written.isError, written.content
    note = written.structuredContent
    assert note["author_kind"] == "agent" and note["status"] == "a_resegmenter"
    assert [n["id"] for n in _json(read)] == [note["id"]]
    assert [n.status for n in list_notes(saved)] == ["a_resegmenter"]
    # « tolérable » n'est pas un statut d'inspection ; « découpage bon » reste
    # aux personnes : le schéma de l'outil ne l'offre pas.
    assert refused.isError and "statut de l'inspection" in refused.content[0].text
    assert schema.isError
    assert twice.isError and "un run ou une inspection" in twice.content[0].text
    assert none.isError and "un run ou une inspection" in none.content[0].text

    # La personne qui relit voit un constat d'agent, pas un avis.
    page = TestClient(create_app(reports_dir=root)).get("/inspections/lot")
    assert page.status_code == 200
    assert "constat d&#x27;agent" in page.text or "constat d'agent" in page.text
