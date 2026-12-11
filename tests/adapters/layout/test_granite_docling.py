"""``GraniteDoclingReader`` : la requête de la fiche du modèle, la réponse DocLang
rendue en ``LAYOUT``, et les pannes en erreurs d'étape — contre un faux serveur
compatible OpenAI sur la boucle locale (aucun réseau public)."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from cinoc.adapters.layout.granite_docling import (
    PROMPT,
    GraniteDoclingReader,
    completion_text,
)
from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.errors import AdapterStepError
from cinoc.domain.layout import CanonicalLayout
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import RunContext

_DOCLANG = (
    '<doclang><text><location value="0"/><location value="0"/>'
    '<location value="256"/><location value="256"/>bonjour</text></doclang>'
)


class _Server(HTTPServer):
    reply: object
    status: int
    seen: list[dict[str, object]]


class _Handler(BaseHTTPRequestHandler):
    server: _Server

    def do_POST(self) -> None:  # noqa: N802 — nom imposé par http.server
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.seen.append({"path": self.path, **json.loads(body)})
        data = json.dumps(self.server.reply).encode()
        self.send_response(self.server.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args: object) -> None:
        del args


@pytest.fixture
def server() -> Iterator[_Server]:
    srv = _Server(("127.0.0.1", 0), _Handler)
    srv.reply = {"choices": [{"message": {"content": _DOCLANG}}]}
    srv.status = 200
    srv.seen = []
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()


def _scene(tmp_path: Path) -> tuple[Artifact, RunContext]:
    from PIL import Image

    image = tmp_path / "doc1.png"
    Image.new("L", (200, 400), 255).save(image)
    art = Artifact(
        id="doc1:initial:image", document_id="doc1",
        type=ArtifactType.IMAGE, uri=str(image),
    )  # fmt: skip
    ctx = RunContext(
        document_id="doc1", code_version="1.0", pipeline_name="granite",
        workspace_uri=str(tmp_path),
    )  # fmt: skip
    return art, ctx


def _reader(srv: _Server) -> GraniteDoclingReader:
    return GraniteDoclingReader(
        endpoint=f"http://127.0.0.1:{srv.server_address[1]}/v1", timeout=10
    )


def test_the_page_is_converted_into_a_filled_layout(
    server: _Server, tmp_path: Path
) -> None:
    art, ctx = _scene(tmp_path)
    out = _reader(server).execute({ArtifactType.IMAGE: art}, {}, ctx, RunControl())
    layout = CanonicalLayout.model_validate_json(
        Path(out.artifacts[ArtifactType.LAYOUT].uri or "").read_bytes()
    )
    page = layout.pages[0]
    assert (page.width, page.height) == (200, 400)
    bbox = page.regions[0].geometry.bbox  # type: ignore[union-attr]
    assert (bbox.width, bbox.height) == (100, 200)
    assert [line.text for line in page.regions[0].lines] == ["bonjour"]
    (request,) = server.seen
    assert request["path"] == "/v1/chat/completions"
    assert request["temperature"] == 0.0 and request["skip_special_tokens"] is False
    content = request["messages"][0]["content"]  # type: ignore[index]
    assert content[0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert content[1] == {"type": "text", "text": PROMPT}


def test_a_server_error_is_a_step_error(server: _Server, tmp_path: Path) -> None:
    server.status, server.reply = 400, {"error": "non"}
    art, ctx = _scene(tmp_path)
    with pytest.raises(AdapterStepError, match="appel au serveur"):
        _reader(server).execute({ArtifactType.IMAGE: art}, {}, ctx, RunControl())


@pytest.mark.parametrize(("reason", "cut"), [("length", True), ("stop", False)])
def test_an_answer_cut_by_the_token_limit_is_declared(
    server: _Server, tmp_path: Path, reason: str, cut: bool
) -> None:
    """Une page dense coupée en route : sa mise en page est gardée, et dite coupée —
    sinon ses blocs manquants passent pour des blocs que le modèle n'a pas vus."""
    server.reply = {
        "choices": [{"message": {"content": _DOCLANG}, "finish_reason": reason}]
    }
    art, ctx = _scene(tmp_path)
    out = _reader(server).execute({ArtifactType.IMAGE: art}, {}, ctx, RunControl())
    assert ArtifactType.LAYOUT in out.artifacts
    assert (out.truncation is not None) is cut
    if cut:
        assert "max_tokens=8192" in (out.truncation or "")


def test_a_large_page_is_read_by_bands_and_put_back_together(
    server: _Server, tmp_path: Path
) -> None:
    """2048 × 512 px, une tuile par bande : quatre demandes, chacune à l'image de sa
    bande, et des régions dans le repère de la page (D-342)."""
    from PIL import Image

    art, ctx = _scene(tmp_path)
    Image.new("L", (512, 2048), 255).save(art.uri or "")
    server.reply = {
        "choices": [{"message": {"content": _DOCLANG}, "finish_reason": "length"}]
    }
    reader = GraniteDoclingReader(
        endpoint=f"http://127.0.0.1:{server.server_address[1]}/v1",
        band_pixels=512 * 512, timeout=10,
    )  # fmt: skip
    out = reader.execute({ArtifactType.IMAGE: art}, {}, ctx, RunControl())
    layout = CanonicalLayout.model_validate_json(
        Path(out.artifacts[ArtifactType.LAYOUT].uri or "").read_bytes()
    )
    (page,) = layout.pages
    assert (page.width, page.height, len(server.seen)) == (512, 2048, 4)
    tops = [region.geometry.bbox.y for region in page.regions]  # type: ignore[union-attr]
    assert tops == [0, 512, 1024, 1536]
    assert "bandes 1, 2, 3, 4 sur 4" in (out.truncation or "")


def test_an_empty_answer_is_not_a_blank_page() -> None:
    with pytest.raises(AdapterStepError, match="aucun texte"):
        completion_text({"choices": [{"message": {"content": " "}}]}, "g")
    with pytest.raises(AdapterStepError, match="inattendue"):
        completion_text({"choices": []}, "g")


def test_settings_are_checked_at_construction() -> None:
    with pytest.raises(AdapterStepError):
        GraniteDoclingReader(endpoint="file:///etc")
    with pytest.raises(AdapterStepError, match="max_tokens"):
        GraniteDoclingReader(endpoint="http://127.0.0.1:1/v1", max_tokens=1)
    with pytest.raises(AdapterStepError, match="band_pixels"):
        GraniteDoclingReader(endpoint="http://127.0.0.1:1/v1", band_pixels=1000)
    reader = GraniteDoclingReader(endpoint="http://127.0.0.1:1/v1", label="b")
    assert reader.name == "granite_docling:b"
