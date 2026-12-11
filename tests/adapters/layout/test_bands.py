"""Page lue par bandes et recousue (QC segmentation Q18, D-342).

Oracles : la géométrie posée à la main. Recoudre une page qu'on vient de couper doit
rendre ses blocs ; deux blocs distincts de part et d'autre d'une coupe le restent.
"""

from __future__ import annotations

from cinoc.adapters.layout._bands import band_edges, stitch
from cinoc.domain.layout import BBox, Geometry, LayoutPage, Line, Region

_W, _EDGES = 1000, (0, 1000, 2000)


def _region(box: tuple[int, int, int, int], text: str, kind: str = "text") -> Region:
    x, y, w, h = box
    return Region(
        id="e1", region_type=kind, lines=(Line(text=text),),
        geometry=Geometry(bbox=BBox(x=x, y=y, width=w, height=h)),
    )  # fmt: skip


def _stitched(above: list[Region], below: list[Region]) -> list[tuple[object, str]]:
    bands = [
        LayoutPage(width=_W, height=1000, regions=tuple(
            r.model_copy(update={"id": f"e{k}"}) for k, r in enumerate(band)
        ))
        for band in (above, below)
    ]  # fmt: skip
    (page,) = stitch(bands, _EDGES, _W).pages
    assert page.reading_order == tuple(r.id for r in page.regions)
    out = []
    for region in page.regions:
        box = region.geometry.bbox  # type: ignore[union-attr]
        text = "|".join(line.text for line in region.lines)
        out.append(((box.x, box.y, box.width, box.height), text))  # type: ignore[union-attr]
    return out


def test_bands_are_as_few_as_the_pixel_budget_allows() -> None:
    assert band_edges(1000, 2000, 0) == (0, 2000)
    assert band_edges(1000, 2000, 2_000_000) == (0, 2000)
    assert band_edges(1000, 2000, 1_999_999) == (0, 1000, 2000)
    assert band_edges(100, 1001, 34_000) == (0, 333, 667, 1001)


def test_a_column_cut_by_the_seam_comes_back_whole() -> None:
    """Chaque colonne retrouve sa suite, pas celle de la voisine."""
    above = [_region((0, 500, 400, 490), "a1"), _region((500, 600, 400, 400), "b1")]
    below = [_region((505, 12, 395, 300), "b2"), _region((0, 0, 400, 200), "a2")]
    assert _stitched(above, below) == [
        ((0, 500, 400, 700), "a1|a2"),
        ((500, 600, 400, 712), "b1|b2"),
    ]


def test_two_blocks_near_a_seam_stay_two() -> None:
    column = _region((0, 500, 400, 490), "colonne")
    for other in (
        _region((0, 0, 1000, 80), "titre large"),
        _region((0, 0, 400, 80), "intertitre", kind="heading"),
        _region((0, 60, 400, 80), "plus bas"),
        _region((500, 0, 400, 80), "autre colonne"),
    ):
        assert len(_stitched([column], [other])) == 2


def test_a_block_crossing_two_seams_is_one_block() -> None:
    bands = [
        LayoutPage(width=_W, height=1000, regions=(_region((0, 0, 400, 1000), t),))
        for t in "abc"
    ]
    (page,) = stitch(bands, (0, 1000, 2000, 3000), _W).pages
    assert len(page.regions) == 1
    assert page.regions[0].geometry.bbox.height == 3000  # type: ignore[union-attr]
