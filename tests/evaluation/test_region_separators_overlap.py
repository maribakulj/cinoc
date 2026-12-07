"""D-336 : les séparateurs ne sont pas des zones à trouver, et deux zones voisines
de la vérité terrain qui se touchent de quelques pixels restent jugées pour les
fusions et les scissions."""

from __future__ import annotations

from cinoc.domain.layout import BBox, CanonicalLayout, Geometry, LayoutPage, Region
from cinoc.evaluation.regions import is_separator, match_pages, page_relations


def _region(
    rid: str, box: tuple[int, int, int, int], kind: str | None = None
) -> Region:
    x0, y0, x1, y1 = box
    geometry = Geometry(bbox=BBox(x=x0, y=y0, width=x1 - x0, height=y1 - y0))
    return Region(id=rid, region_type=kind, geometry=geometry)


def _layout(*regions: Region) -> CanonicalLayout:
    return CanonicalLayout(
        pages=(LayoutPage(width=1000, height=1000, regions=regions),)
    )


def test_separators_of_both_formats_are_recognised() -> None:
    for declared in ("SeparatorRegion", "separator", "graphical", " Graphical "):
        assert is_separator(declared)
    for declared in (None, "", "GraphicRegion", "illustration", "paragraph"):
        assert not is_separator(declared)


def test_a_separator_is_a_unit_on_neither_side() -> None:
    """La VT a une colonne et un filet ; la sortie, la colonne et un filet ALTO
    ailleurs : une paire, rien de manqué ni en trop."""
    truth = _layout(
        _region("col", (100, 100, 400, 900), "paragraph"),
        _region("filet", (450, 100, 452, 900), "SeparatorRegion"),
    )
    output = _layout(
        _region("b1", (100, 100, 400, 900)),
        _region("g1", (600, 50, 900, 52), "graphical"),
    )
    (page,) = match_pages(truth, output, inherited=False)
    assert [r.id for r in page.refs] == ["col"]
    assert [r.id for r in page.hyps] == ["b1"]
    assert page.pairs == ((0, 0),)


def test_neighbours_touching_by_a_few_pixels_are_still_judged() -> None:
    """Deux paragraphes qui se recouvrent de 2 lignes de pixels (2 % de la plus
    petite) : la sortie coupe le premier en deux, c'est une scission."""
    truth = _layout(
        _region("p1", (100, 100, 400, 300)),
        _region("p2", (100, 296, 400, 500)),
    )
    output = _layout(
        _region("a", (100, 100, 400, 200)),
        _region("b", (100, 200, 400, 300)),
        _region("c", (100, 300, 400, 500)),
    )
    relations = page_relations(match_pages(truth, output, inherited=False)[0])
    assert relations.crossing == frozenset()
    assert relations.split == frozenset({0})
    assert relations.fragments == frozenset({0, 1})


def test_a_region_half_inside_another_is_left_out() -> None:
    """Une légende à moitié dans l'image : ni l'une ni l'autre n'est jugée."""
    truth = _layout(
        _region("image", (100, 100, 500, 500), "ImageRegion"),
        _region("legende", (100, 450, 500, 550), "caption"),
        _region("col", (600, 100, 900, 900)),
    )
    relations = page_relations(match_pages(truth, truth, inherited=False)[0])
    assert relations.crossing == frozenset({0, 1})
    assert relations.healthy == 1


def test_an_identical_segmentation_is_never_a_merge_nor_a_split() -> None:
    """La garantie du seuil : sous la moitié de la plus petite, la vérité terrain
    rendue telle quelle n'a ni fusion ni scission."""
    truth = _layout(
        _region("p1", (100, 100, 400, 300)),
        _region("p2", (100, 251, 400, 500)),  # 49 lignes sur 200 : moins de moitié
        _region("p3", (380, 100, 700, 300)),
    )
    relations = page_relations(match_pages(truth, truth, inherited=False)[0])
    assert relations.crossing == frozenset()
    assert relations.merged == relations.split == frozenset()
