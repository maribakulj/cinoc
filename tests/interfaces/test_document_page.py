"""Un document vu par l'index (D-409) : ses textes comparés, ses occurrences à
leur place, et la boîte de leur ligne — seulement quand l'index a vérifié que
la ligne du texte noté est celle de l'ALTO. La fonction ``app``, puis ses
transports : la page Document, l'image de ligne, l'outil MCP ``line_image``."""

from __future__ import annotations

import asyncio
import base64
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import ImageContent
from PIL import Image

from cinoc.app import run
from cinoc.app.demo import DEMO_ENGINES, demo_run_spec
from cinoc.app.document_errors import (
    document_errors,
    line_box,
    units_on_image,
)
from cinoc.app.error_index import ErrorIndexError, build_error_index
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.results import dump_run_result
from cinoc.app.resume import ResumeStore
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.run_spec import RunSpec
from cinoc.interfaces.mcp_server import build_server
from cinoc.interfaces.web.app import create_app

TRUTH = ("Icy commence", "le prologue", "de Jehan")
READ = {"tesseract": "Icy commence\nle prologve\nde Jehan", "pero": "\n".join(TRUTH)}


def _alto(lines: tuple[str, ...]) -> str:
    rows = "".join(
        f'<TextLine ID="l{k}" HPOS="100" VPOS="{100 * k}" WIDTH="800" HEIGHT="80">'
        + "<SP/>".join(f'<String CONTENT="{w}"/>' for w in line.split())
        + "</TextLine>"
        for k, line in enumerate(lines, start=1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<alto xmlns="http://www.loc.gov/standards/alto/ns-v4#">'
        '<Layout><Page ID="p" WIDTH="1000" HEIGHT="500"><PrintSpace>'
        f'<TextBlock ID="b">{rows}</TextBlock>'
        "</PrintSpace></Page></Layout></alto>"
    )


def _registry() -> ModuleRegistry:
    registry = ModuleRegistry()
    register_default_modules(registry)
    return registry


def _indexed(root: Path, alto_lines: tuple[str, ...]) -> Path:
    (root / "p1.gt.txt").write_text("\n".join(TRUTH), encoding="utf-8")
    (root / "p1.alto.xml").write_text(_alto(alto_lines), encoding="utf-8")
    Image.new("RGB", (2000, 1000), "white").save(root / "p1.png")
    for label in DEMO_ENGINES:
        (root / f"p1.{label}.txt").write_text(READ[label], encoding="utf-8")
    document = DocumentRef(
        id="p1",
        image_uri=str(root / "p1.png"),
        ground_truths=(
            GroundTruthRef(type=ArtifactType.RAW_TEXT, uri=str(root / "p1.gt.txt")),
            GroundTruthRef(type=ArtifactType.ALTO_XML, uri=str(root / "p1.alto.xml")),
        ),
    )
    spec: RunSpec = demo_run_spec(CorpusSpec(name="p", documents=(document,)))
    result = run(
        spec,
        registry=_registry(),
        code_version="t",
        paths_root=root,
        resume_store=ResumeStore(root / "cache"),
    )
    dump_run_result(result, root / "run.json")
    build_error_index(
        root / "run.json",
        spec,
        resume_dir=root / "cache",
        registry=_registry(),
        code_version="t",
        paths_root=root,
    )
    return root / "run.json"


def test_an_occurrence_has_its_line_box_when_the_alto_is_the_scored_text(
    tmp_path: Path,
) -> None:
    path = _indexed(tmp_path, TRUTH)
    seen = document_errors(path, "p1", "texte")
    by_pipeline = {u.pipeline: u for u in seen.units}
    wrong = by_pipeline["tesseract"]
    assert [(o.reference, o.hypothesis, o.line) for o in wrong.occurrences] == [
        ("u", "v", 2)
    ]
    (found,) = wrong.occurrences
    assert wrong.reference[found.ref_start : found.ref_end] == "u"
    assert wrong.hypothesis[found.hyp_start : found.hyp_end] == "v"
    assert by_pipeline["pero"].occurrences == ()
    assert [b.line for b in seen.lines] == [1, 2, 3]
    box = line_box(path, "texte", "tesseract", "p1", 2)
    assert (box.left, box.top, box.width, box.height) == (0.1, 0.4, 0.8, 0.16)
    assert ("texte", "tesseract", "p1") in units_on_image(path)


def test_no_box_when_the_alto_is_not_the_scored_text(tmp_path: Path) -> None:
    """Une ALTO dont le texte diffère de la VT notée : la ligne 2 du texte noté
    n'est peut-être pas la ligne 2 de l'ALTO — pas de boîte, jamais devinée."""
    path = _indexed(tmp_path, ("Icy commence le prologue", "de Jehan"))
    seen = document_errors(path, "p1", "texte")
    assert seen.lines == ()
    assert not any(u.lines_on_image for u in seen.units)
    with pytest.raises(ErrorIndexError, match="pas vérifiées"):
        line_box(path, "texte", "tesseract", "p1", 1)


def test_unknown_document_or_view_is_refused_by_name(tmp_path: Path) -> None:
    path = _indexed(tmp_path, TRUTH)
    with pytest.raises(ErrorIndexError, match="'p9'"):
        document_errors(path, "p9")
    with pytest.raises(ErrorIndexError, match="'textes'"):
        document_errors(path, "p1", "textes")


def test_the_document_page_draws_the_lines_and_places_the_occurrences(
    tmp_path: Path,
) -> None:
    _indexed(tmp_path, TRUTH)
    client = TestClient(create_app(reports_dir=tmp_path))
    page = client.get("/reports/run/document/p1", params={"view": "texte"})
    assert page.status_code == 200
    assert 'class="doc-line flagged" id="l2"' in page.text
    assert 'class="doc-line" id="l1"' in page.text
    # L'occurrence est marquée dans les deux textes et liée à sa ligne.
    assert page.text.count('class="err-ref" href="#o-') == 1
    assert '<a href="#l2">2</a>' in page.text
    errors = client.get("/reports/run/errors", params={"view": "texte"}).text
    assert '<img class="err-line"' in errors
    assert "/reports/run/document/p1?view=texte" in errors
    line = client.get(
        "/reports/run/line/p1",
        params={"view": "texte", "pipeline": "tesseract", "line": 2},
    )
    assert line.status_code == 200 and line.headers["content-type"] == "image/jpeg"
    with Image.open(io.BytesIO(line.content)) as crop:
        # La boîte (0,1 ; 0,4 ; 0,8 ; 0,16) d'une page de 2000 × 1000, plus la
        # marge : une ligne, pas la page.
        assert crop.size[0] / crop.size[1] > 8


def test_no_line_image_without_verified_lines(tmp_path: Path) -> None:
    _indexed(tmp_path, ("Icy commence le prologue", "de Jehan"))
    client = TestClient(create_app(reports_dir=tmp_path))
    line = client.get(
        "/reports/run/line/p1",
        params={"view": "texte", "pipeline": "tesseract", "line": 1},
    )
    assert line.status_code == 404
    page = client.get("/reports/run/document/p1").text
    assert "doc-line" not in page.split("<figure", 1)[1].split("</figure>")[0]
    assert '<img class="err-line"' not in client.get("/reports/run/errors").text


def test_an_agent_looks_at_the_line_of_an_occurrence(tmp_path: Path) -> None:
    _indexed(tmp_path, TRUTH)

    async def go() -> object:
        async with create_connected_server_and_client_session(
            build_server(tmp_path)._mcp_server  # noqa: SLF001
        ) as client:
            return await client.call_tool(
                "line_image",
                {
                    "run": "run",
                    "view": "texte",
                    "pipeline": "tesseract",
                    "document": "p1",
                    "line": 2,
                },
            )

    reply = asyncio.run(go())
    assert not reply.isError  # type: ignore[attr-defined]
    (block,) = reply.content  # type: ignore[attr-defined]
    assert isinstance(block, ImageContent)
    with Image.open(io.BytesIO(base64.b64decode(block.data))) as crop:
        assert crop.size[0] / crop.size[1] > 8
