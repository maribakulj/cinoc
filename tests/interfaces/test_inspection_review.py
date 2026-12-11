"""Juger des découpages dans ``cinoc serve`` (D-422) : une inspection enregistrée,
servie, et le carnet de revue qui garde l'avis de chaque découpage — une personne
seule le valide, un découpage refait se dit d'une autre inspection."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cinoc.app import run
from cinoc.app.demo import demo_run_spec, write_demo_corpus
from cinoc.app.inspection import load_inspection
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.notebook import NotebookError, NoteInput, add_note, list_notes
from cinoc.app.results import dump_run_result
from cinoc.domain.layout import BBox, CanonicalLayout, Geometry, LayoutPage, Region
from cinoc.interfaces.cli import main
from cinoc.interfaces.web.app import create_app

Image = pytest.importorskip("PIL.Image")
CSRF = {"X-Cinoc-CSRF": "1"}


def _layout(y: int) -> str:
    region = Region(
        id="a",
        region_type="text",
        geometry=Geometry(bbox=BBox(x=10, y=y, width=90, height=40)),
    )
    page = LayoutPage(width=200, height=300, regions=(region,), reading_order=("a",))
    return CanonicalLayout(pages=(page,)).model_dump_json()


def _inspect(root: Path, y: int = 10) -> Path:
    """Deux pages, deux découpages, l'inspection posée sous ``rapports/inspections``."""
    images = root / "pages"
    images.mkdir(exist_ok=True)
    for name in ("p1", "p2"):
        Image.new("RGB", (200, 300), "white").save(images / f"{name}.png")
        for view in ("entiere", "bandes"):
            (root / view).mkdir(exist_ok=True)
            (root / view / f"{name}.layout.json").write_text(_layout(y), "utf-8")
    saved = root / "rapports" / "inspections" / "lot.json"
    saved.parent.mkdir(parents=True, exist_ok=True)
    code = main(
        [
            "inspect",
            str(images),
            "--layouts",
            f"entiere={root / 'entiere'}",
            "--layouts",
            f"bandes={root / 'bandes'}",
            "--output",
            str(root / "lot.html"),
            "--json",
            str(saved),
        ]
    )
    assert code == 0
    return saved


def _note(**fields: object) -> NoteInput:
    return NoteInput.model_validate(
        {"author": "relectrice", "document": "p1", **fields}
    )


def test_an_inspection_is_saved_and_read_back(tmp_path: Path) -> None:
    saved = _inspect(tmp_path)
    inspection = load_inspection(saved)
    assert inspection is not None and inspection.views == ("entiere", "bandes")
    assert sorted(inspection.images) == ["p1", "p2"]
    first = saved.read_bytes()
    _inspect(tmp_path)
    assert saved.read_bytes() == first  # mêmes découpages, mêmes octets


def test_a_person_validates_a_layout_an_agent_cannot(tmp_path: Path) -> None:
    saved = _inspect(tmp_path)
    add_note(saved, _note(view="bandes", status="decoupage_bon"), author_kind="person")
    add_note(
        saved,
        _note(view="entiere", status="a_resegmenter", text="colonnes fusionnées"),
        author_kind="person",
    )
    with pytest.raises(NotebookError, match="réservé aux personnes"):
        add_note(
            saved,
            _note(view="bandes", status="decoupage_bon", evidence=[{"document": "p1"}]),
            author_kind="agent",
        )
    notes = list_notes(saved)
    assert [(n.view, n.status) for n in notes] == [
        ("bandes", "decoupage_bon"),
        ("entiere", "a_resegmenter"),
    ]


@pytest.mark.parametrize(
    ("fields", "said"),
    [
        (
            {"view": "colonnes", "status": "a_voir"},
            "vue 'colonnes' absente de l'inspection",
        ),
        (
            {"document": "p9", "status": "a_voir"},
            "document 'p9' absent de l'inspection",
        ),
        (
            {"view": "bandes", "status": "confirme"},
            "n'est pas un statut de l'inspection",
        ),
        ({"view": "bandes", "pipeline": "x", "text": "?"}, "pipeline 'x' absent"),
    ],
)
def test_a_note_outside_the_inspection_is_refused_by_name(
    tmp_path: Path, fields: dict[str, object], said: str
) -> None:
    with pytest.raises(NotebookError, match=said):
        add_note(_inspect(tmp_path), _note(**fields), author_kind="person")


def test_a_run_does_not_take_a_layout_verdict(tmp_path: Path) -> None:
    registry = ModuleRegistry()
    register_default_modules(registry)
    result = run(
        demo_run_spec(write_demo_corpus(tmp_path)),
        registry=registry,
        code_version="t",
        paths_root=tmp_path,
    )
    path = tmp_path / "demo.json"
    dump_run_result(result, path)
    document = result.documents[0].document_id
    with pytest.raises(NotebookError, match="n'est pas un statut du run"):
        add_note(
            path, _note(document=document, status="decoupage_bon"), author_kind="person"
        )


def test_a_layout_redone_makes_the_verdict_stale(tmp_path: Path) -> None:
    saved = _inspect(tmp_path)
    add_note(saved, _note(view="bandes", status="decoupage_bon"), author_kind="person")
    _inspect(tmp_path, y=50)
    (note,) = list_notes(saved)
    assert note.stale


def test_the_served_page_reviews_each_layout(tmp_path: Path) -> None:
    saved = _inspect(tmp_path)
    client = TestClient(create_app(reports_dir=tmp_path / "rapports"))
    home = client.get("/").text
    assert 'href="/inspections/lot?lang=fr"' in home
    page = client.get("/inspections/lot")
    assert page.status_code == 200
    assert "sha256-" in page.headers["content-security-policy"]  # le script du rendu
    html = page.text
    assert html.count('class="note-form"') == 4  # 2 pages × 2 découpages
    assert 'data-document="p1" data-view="bandes"' in html
    assert 'value="decoupage_bon"' in html and "/static/js/notebook.js" in html
    assert '<image href="/inspections/lot/image/p1"' in html
    image = client.get("/inspections/lot/image/p1")
    assert image.status_code == 200 and image.headers["content-type"] == "image/jpeg"
    assert client.get("/inspections/lot/image/p9").status_code == 404
    verdict = {
        "author": "r",
        "document": "p1",
        "view": "bandes",
        "status": "decoupage_bon",
    }
    assert client.post("/api/inspections/lot/notes", json=verdict).status_code == 403
    written = client.post("/api/inspections/lot/notes", json=verdict, headers=CSRF)
    assert written.status_code == 201, written.text
    refused = client.post(
        "/api/inspections/lot/notes", json={**verdict, "view": "x"}, headers=CSRF
    )
    assert refused.status_code == 422 and "'x'" in refused.text
    assert ">Découpage bon</span> · r," in client.get("/inspections/lot").text
    assert main(["notes", "list", str(saved)]) == 0


def test_an_unknown_inspection_is_not_found(tmp_path: Path) -> None:
    _inspect(tmp_path)
    (tmp_path / "rapports" / "inspections" / "autre.json").write_text("{}", "utf-8")
    client = TestClient(create_app(reports_dir=tmp_path / "rapports"))
    for name in ("absente", "autre", "..%2Flot"):
        assert client.get(f"/inspections/{name}").status_code == 404


def test_a_public_instance_shows_the_verdicts_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = _inspect(tmp_path)
    add_note(saved, _note(view="bandes", status="decoupage_bon"), author_kind="person")
    monkeypatch.setenv("CINOC_PUBLIC_MODE", "1")
    client = TestClient(create_app(reports_dir=tmp_path / "rapports"))
    html = client.get("/inspections/lot").text
    assert ">Découpage bon</span>" in html
    assert 'class="note-form"' not in html and "notebook.js" not in html
    reply = client.post(
        "/api/inspections/lot/notes",
        json={"author": "r", "document": "p1", "view": "bandes", "status": "a_voir"},
        headers=CSRF,
    )
    assert reply.status_code == 403
