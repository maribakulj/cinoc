"""DocLang (Granite Docling) → ``CanonicalLayout`` : positions sur la grille de 512,
type par balise, texte en clair ou en CDATA, tolérance aux sorties mal formées."""

from __future__ import annotations

import pytest

from cinoc.formats.doclang import GRID, doclang_to_layout


def _loc(*values: int) -> str:
    return "".join(f'<location value="{v}"/>' for v in values)


_DOC = (
    "<doclang>"
    f'<page_header><layer value="furniture"/>{_loc(0, 0, 256, 32)}'
    "<![CDATA[L'HUMANITÉ]]></page_header>"
    f'<heading level="2">{_loc(0, 64, 512, 128)}Nouvelles &amp; dépêches</heading>'
    f"<text>{_loc(256, 128, 512, 512)}première \t ligne\n\nseconde</text>"
    f"<picture>{_loc(0, 128, 256, 256)}</picture>"
    "</doclang>"
)


def test_elements_become_typed_located_regions() -> None:
    page = doclang_to_layout(_DOC, width=1024, height=2048).pages[0]
    assert (page.width, page.height) == (1024, 2048)
    kinds = [(r.id, r.region_type) for r in page.regions]
    assert kinds == [
        ("e1", "page_header"), ("e2", "heading"), ("e3", "text"), ("e4", "picture"),
    ]  # fmt: skip
    box = page.regions[2].geometry.bbox  # type: ignore[union-attr]
    assert (box.x, box.y, box.width, box.height) == (512, 512, 512, 1536)
    assert page.reading_order == ("e1", "e2", "e3", "e4")


def test_text_is_read_in_clear_cdata_and_lines_without_geometry() -> None:
    page = doclang_to_layout(_DOC, width=1024, height=2048).pages[0]
    texts = [[line.text for line in r.lines] for r in page.regions]
    assert texts == [
        ["L'HUMANITÉ"], ["Nouvelles & dépêches"], ["première ligne", "seconde"], [],
    ]  # fmt: skip
    assert all(line.geometry is None for r in page.regions for line in r.lines)


def test_a_truncated_output_keeps_what_was_read() -> None:
    truncated = f"<doclang><text>{_loc(0, 0, GRID, 10)}début coupé"
    page = doclang_to_layout(truncated, width=100, height=100).pages[0]
    assert [line.text for line in page.regions[0].lines] == ["début coupé"]


def test_degenerate_boxes_and_text_outside_elements() -> None:
    doc = f"hors élément<text>{_loc(10, 10, 10, 20)}vide</text>"
    page = doclang_to_layout(doc, width=100, height=100).pages[0]
    assert page.regions[0].geometry is None
    assert doclang_to_layout("<doclang>rien</doclang>", width=9, height=9).pages[
        0
    ].regions == ()


def test_invalid_dimensions_are_refused() -> None:
    with pytest.raises(ValueError, match="dimensions"):
        doclang_to_layout(_DOC, width=0, height=10)
