"""Attribution des erreurs de segmentation par région de la VT (QC segmentation
Q8b, D-328) : tests à réponse connue sur deux colonnes de deux lignes."""

from __future__ import annotations

from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    Region,
)
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.qc_payloads import RegionAttribution, RegionAttributionPayload
from cinoc.evaluation.region_attribution import RegionAttributionCollector


def _box(x: int, y: int, w: int = 400, h: int = 40) -> Geometry:
    return Geometry(bbox=BBox(x=x, y=y, width=w, height=h))


def _line(text: str, x: int, y: int, w: int = 400) -> Line:
    return Line(text=text, geometry=_box(x, y, w))


def _layout(*regions: Region) -> CanonicalLayout:
    return CanonicalLayout(
        pages=(LayoutPage(width=1000, height=1000, regions=regions),)
    )


def _column(rid: str, x: int, *texts: str, kind: str | None = None) -> Region:
    return Region(
        id=rid,
        region_type=kind,
        geometry=_box(x, 100, 400, 60 * len(texts)),
        lines=tuple(_line(t, x, 100 + 60 * k) for k, t in enumerate(texts)),
    )


_GT = _layout(
    _column("g", 50, "aaaaa", "bbbbb", kind="MainZone"),
    _column("d", 550, "cccc", "dddd", kind="advertisement"),
)


def _rows(
    hyp: CanonicalLayout, *, textless: bool = False
) -> dict[str | None, RegionAttribution]:
    collector = RegionAttributionCollector()
    collector.observe(
        "GG",
        DocContext(
            document_id="p",
            reference=_GT,
            hypothesis=hyp,
            layout_text_level="absent" if textless else "present",
        ),
    )
    analysis = collector.build("structure")
    assert analysis is not None
    assert isinstance(analysis.payload, RegionAttributionPayload)
    return {row.region_id: row for row in analysis.payload.rows}


def _counts(row: RegionAttribution) -> tuple[int | None, int, int, int, int, int]:
    return (row.errors, row.lines, row.missed, row.split, row.merged, row.crossing)


def test_the_ground_truth_against_itself_has_no_error() -> None:
    rows = _rows(_GT)
    assert set(rows) == {"g", "d"}
    assert _counts(rows["g"]) == (0, 2, 0, 0, 0, 0)
    assert (rows["g"].region_type, rows["g"].chars) == ("main_text", 11)
    assert (rows["d"].region_type, rows["d"].chars) == ("advertisement", 9)


def test_a_missed_line_is_attributed_to_its_region() -> None:
    hyp = _layout(_column("g", 50, "aaaaa"), _GT.pages[0].regions[1])
    rows = _rows(hyp)
    assert _counts(rows["g"]) == (6, 2, 1, 0, 0, 0)
    assert _counts(rows["d"]) == (0, 2, 0, 0, 0, 0)


def test_a_split_line_costs_its_break() -> None:
    hyp = _layout(
        Region(id="x", lines=(
            _line("aa", 50, 100, w=180), _line("aaa", 250, 100, w=200),
            _line("bbbbb", 50, 160),
        )),
        _GT.pages[0].regions[1],
    )  # fmt: skip
    assert _counts(_rows(hyp)["g"]) == (1, 2, 0, 1, 0, 0)


def test_lines_across_both_columns_are_crossing_and_merged() -> None:
    """Les deux colonnes lues comme une seule : deux lignes de la sortie, chacune
    candidate de deux lignes de la VT, de deux régions."""
    hyp = _layout(
        Region(id="x", lines=(
            _line("aaaaa cccc", 50, 100, w=900), _line("bbbbb dddd", 50, 160, w=900),
        )),
    )  # fmt: skip
    rows = _rows(hyp)
    for region in ("g", "d"):
        _, lines, missed, split, merged, crossing = _counts(rows[region])
        assert (lines, missed, split, merged, crossing) == (2, 0, 0, 2, 2)
    # Recouvrement égal des deux colonnes : la première région de la VT l'emporte.
    assert rows["d"].errors == 9 and rows["g"].errors == 10


def test_text_inside_a_block_but_outside_its_lines_has_no_region() -> None:
    """Une ligne de la sortie sous la dernière ligne d'une colonne : dans le bloc de
    la VT (jugée), hors de la boîte de ses lignes (aucune région) — ses 2
    caractères comptent en insertions, sur la ligne sans région."""
    stray = Line(text="zz", geometry=_box(50, 205, h=10))
    hyp = _layout(*_GT.pages[0].regions, Region(id="x", lines=(stray,)))
    row = _rows(hyp)[None]
    assert (row.errors, row.chars, row.region_type) == (2, 0, None)


def test_a_segmenter_without_text_keeps_its_segmentation_errors() -> None:
    hyp = _layout(_column("g", 50, "aaaaa"), _GT.pages[0].regions[1])
    row = _rows(hyp, textless=True)["g"]
    assert row.errors is None and row.missed == 1


def test_nothing_observed_builds_nothing() -> None:
    assert RegionAttributionCollector().build("structure") is None


def test_a_ground_truth_of_regions_only_has_text_rows_without_lines() -> None:
    """Une VT à régions seules (D-335) : une ligne par région, son texte jugé, ses
    comptes de lignes nuls — le grain ligne n'y est pas mesurable."""
    regions_only = _layout(
        *(
            region.model_copy(
                update={"lines": tuple(Line(text=x.text) for x in region.lines)}
            )
            for region in _GT.pages[0].regions
        )
    )
    collector = RegionAttributionCollector()
    collector.observe(
        "GN",
        DocContext(
            document_id="p",
            reference=regions_only,
            hypothesis=_layout(_column("g", 50, "aaaaa"), _GT.pages[0].regions[1]),
            layout_text_level="present",
        ),
    )
    analysis = collector.build("structure")
    assert analysis is not None
    assert isinstance(analysis.payload, RegionAttributionPayload)
    rows = {row.region_id: row for row in analysis.payload.rows}
    assert _counts(rows["g"]) == (6, 0, 0, 0, 0, 0)
    assert _counts(rows["d"]) == (0, 0, 0, 0, 0, 0)
    assert rows["g"].region_type == "main_text"
