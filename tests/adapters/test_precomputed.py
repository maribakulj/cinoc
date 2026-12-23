"""``PrecomputedTextAdapter`` — lecture de texte pré-calculé, en tant que Module."""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.adapters.ocr.precomputed import PrecomputedTextAdapter
from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.errors import AdapterStepError, RunCancelledError
from cinoc.pipeline.protocols import Module
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import RunContext


def _ctx() -> RunContext:
    return RunContext(document_id="doc1", code_version="t", pipeline_name="p")


def _image(path: Path) -> Artifact:
    return Artifact(
        id="doc1:init:image",
        document_id="doc1",
        type=ArtifactType.IMAGE,
        uri=str(path),
    )


def test_satisfies_module_protocol() -> None:
    adapter = PrecomputedTextAdapter(source_label="tesseract")
    assert isinstance(adapter, Module)
    assert adapter.name == "precomputed:tesseract"
    assert adapter.version
    assert adapter.input_types == frozenset({ArtifactType.IMAGE})
    assert adapter.output_types == frozenset({ArtifactType.RAW_TEXT})


def test_reads_precomputed_text(tmp_path: Path) -> None:
    image = tmp_path / "folio_001.png"
    (tmp_path / "folio_001.tesseract.txt").write_text(
        "Icy commence le prologue", encoding="utf-8"
    )
    adapter = PrecomputedTextAdapter(source_label="tesseract")
    out = adapter.execute(
        {ArtifactType.IMAGE: _image(image)}, {}, _ctx(), RunControl()
    )
    art = out.artifacts[ArtifactType.RAW_TEXT]
    assert art.type == ArtifactType.RAW_TEXT
    assert art.uri is not None and art.uri.endswith("folio_001.tesseract.txt")
    assert art.content_hash is not None
    assert len(art.content_hash) == 64


def test_missing_file_raises(tmp_path: Path) -> None:
    adapter = PrecomputedTextAdapter(source_label="tesseract")
    with pytest.raises(AdapterStepError):
        adapter.execute(
            {ArtifactType.IMAGE: _image(tmp_path / "absent.png")},
            {}, _ctx(), RunControl(),
        )


def test_missing_image_raises() -> None:
    adapter = PrecomputedTextAdapter(source_label="tesseract")
    with pytest.raises(AdapterStepError):
        adapter.execute({}, {}, _ctx(), RunControl())


def test_non_utf8_raises(tmp_path: Path) -> None:
    image = tmp_path / "doc.png"
    (tmp_path / "doc.bad.txt").write_bytes(b"\xff\xfe\x00\x01")
    adapter = PrecomputedTextAdapter(source_label="bad")
    with pytest.raises(AdapterStepError):
        adapter.execute(
            {ArtifactType.IMAGE: _image(image)}, {}, _ctx(), RunControl()
        )


def test_invalid_label_raises() -> None:
    with pytest.raises(AdapterStepError):
        PrecomputedTextAdapter(source_label="bad label!")


def test_cancellation_raises(tmp_path: Path) -> None:
    image = tmp_path / "doc.png"
    (tmp_path / "doc.tesseract.txt").write_text("x", encoding="utf-8")
    adapter = PrecomputedTextAdapter(source_label="tesseract")
    control = RunControl()
    control.trigger_cancel()
    with pytest.raises(RunCancelledError):
        adapter.execute(
            {ArtifactType.IMAGE: _image(image)}, {}, _ctx(), control
        )


# -- Un fichier par chaîne : ``<label>.jsonl`` --------------------------------


def _ctx_ws(tmp_path: Path, document_id: str = "doc1") -> RunContext:
    workspace = tmp_path / "ws"
    workspace.mkdir(exist_ok=True)
    return RunContext(
        document_id=document_id,
        code_version="t",
        pipeline_name="p",
        workspace_uri=str(workspace),
    )


def _jsonl(path: Path, *lines: str) -> None:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_reads_the_document_line_of_the_label_jsonl(tmp_path: Path) -> None:
    """Une ligne par document : ce qu'écrit un lecteur lancé ailleurs."""
    _jsonl(
        tmp_path / "flash.jsonl",
        '{"id": "doc0", "text": "autre"}',
        '{"id": "doc1", "text": "Icy commence\\nle prologue"}',
    )
    adapter = PrecomputedTextAdapter(source_label="flash")
    out = adapter.execute(
        {ArtifactType.IMAGE: _image(tmp_path / "doc1.png")},
        {}, _ctx_ws(tmp_path), RunControl(),
    )
    art = out.artifacts[ArtifactType.RAW_TEXT]
    assert art.uri is not None
    assert Path(art.uri).read_text(encoding="utf-8") == "Icy commence\nle prologue"
    reference = PrecomputedTextAdapter(source_label="ref")
    (tmp_path / "doc1.ref.txt").write_text(
        "Icy commence\nle prologue", encoding="utf-8"
    )
    meme = reference.execute(
        {ArtifactType.IMAGE: _image(tmp_path / "doc1.png")}, {}, _ctx(), RunControl()
    )
    # même texte, même empreinte : les deux voies sont indiscernables en aval
    assert art.content_hash == meme.artifacts[ArtifactType.RAW_TEXT].content_hash


def test_two_sources_for_one_document_are_refused(tmp_path: Path) -> None:
    """Le ``.txt`` et la ligne du ``.jsonl`` : on n'en préfère aucun en silence."""
    (tmp_path / "doc1.flash.txt").write_text("a", encoding="utf-8")
    _jsonl(tmp_path / "flash.jsonl", '{"id": "doc1", "text": "b"}')
    adapter = PrecomputedTextAdapter(source_label="flash")
    with pytest.raises(AdapterStepError, match="deux sources"):
        adapter.execute(
            {ArtifactType.IMAGE: _image(tmp_path / "doc1.png")},
            {}, _ctx_ws(tmp_path), RunControl(),
        )


def test_a_jsonl_without_the_document_falls_back_to_its_txt(tmp_path: Path) -> None:
    """Le ``.jsonl`` d'un label peut ne couvrir qu'une partie du corpus."""
    (tmp_path / "doc1.flash.txt").write_text("a", encoding="utf-8")
    _jsonl(tmp_path / "flash.jsonl", '{"id": "autre", "text": "b"}')
    out = PrecomputedTextAdapter(source_label="flash").execute(
        {ArtifactType.IMAGE: _image(tmp_path / "doc1.png")},
        {}, _ctx_ws(tmp_path), RunControl(),
    )
    assert str(out.artifacts[ArtifactType.RAW_TEXT].uri).endswith("doc1.flash.txt")


def test_neither_source_names_both(tmp_path: Path) -> None:
    _jsonl(tmp_path / "flash.jsonl", '{"id": "autre", "text": "b"}')
    with pytest.raises(AdapterStepError, match=r"doc1\.flash\.txt.*flash\.jsonl"):
        PrecomputedTextAdapter(source_label="flash").execute(
            {ArtifactType.IMAGE: _image(tmp_path / "doc1.png")},
            {}, _ctx_ws(tmp_path), RunControl(),
        )


@pytest.mark.parametrize(
    ("lines", "motif"),
    [
        (('{"id": "doc1", "text": "a"', ), "JSON invalide"),
        (('["doc1", "a"]',), "deux chaînes"),
        (('{"id": "doc1", "text": 3}',), "deux chaînes"),
        (('{"id": "doc1", "text": "a"}', '{"id": "doc1", "text": "b"}'), "répété"),
    ],
)
def test_an_ambiguous_jsonl_is_refused_with_its_line(
    tmp_path: Path, lines: tuple[str, ...], motif: str
) -> None:
    _jsonl(tmp_path / "flash.jsonl", *lines)
    with pytest.raises(AdapterStepError, match=motif):
        PrecomputedTextAdapter(source_label="flash").execute(
            {ArtifactType.IMAGE: _image(tmp_path / "doc1.png")},
            {}, _ctx_ws(tmp_path), RunControl(),
        )


def test_a_rewritten_jsonl_is_read_again(tmp_path: Path) -> None:
    """Le fichier est lu une fois par état (date, taille), pas une fois pour toutes."""
    chemin = tmp_path / "flash.jsonl"
    adapter = PrecomputedTextAdapter(source_label="flash")
    textes = []
    for texte in ("avant", "après, plus long"):
        _jsonl(chemin, f'{{"id": "doc1", "text": "{texte}"}}')
        out = adapter.execute(
            {ArtifactType.IMAGE: _image(tmp_path / "doc1.png")},
            {}, _ctx_ws(tmp_path), RunControl(),
        )
        textes.append(Path(str(out.artifacts[ArtifactType.RAW_TEXT].uri)).read_text())
    assert textes == ["avant", "après, plus long"]


def test_the_jsonl_is_declared_only_when_it_exists(tmp_path: Path) -> None:
    """Sans ``.jsonl``, la clé de reprise est celle d'avant (une archive se re-note
    hors ligne) ; qu'il apparaisse la change, donc fait relire l'unité."""
    from cinoc.domain.documents import DocumentRef

    document = DocumentRef(id="doc1", image_uri=str(tmp_path / "doc1.png"))
    adapter = PrecomputedTextAdapter(source_label="flash")
    assert adapter.unit_inputs(document) == (tmp_path / "doc1.flash.txt",)
    _jsonl(tmp_path / "flash.jsonl", '{"id": "doc1", "text": "a"}')
    assert adapter.unit_inputs(document) == (
        tmp_path / "doc1.flash.txt",
        tmp_path / "flash.jsonl",
    )
