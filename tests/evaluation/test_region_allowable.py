"""D-337 : les fusions et découpages **admissibles** — paragraphes qui se suivent
dans un même groupe ordonné et empilés, coupe horizontale — sont comptés à part
des autres, qui brouillent la lecture."""

from __future__ import annotations

from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    OrderGroup,
    Region,
)
from cinoc.evaluation.regions import (
    match_pages,
    page_relations,
    relation_counts,
    stacked,
)


def _region(
    rid: str, box: tuple[int, int, int, int], kind: str | None = None
) -> Region:
    x0, y0, x1, y1 = box
    geometry = Geometry(bbox=BBox(x=x0, y=y0, width=x1 - x0, height=y1 - y0))
    return Region(id=rid, region_type=kind, geometry=geometry)


def _layout(
    regions: tuple[Region, ...], order: tuple[str | OrderGroup, ...] | None = None
) -> CanonicalLayout:
    return CanonicalLayout(
        pages=(
            LayoutPage(
                width=1000,
                height=1000,
                regions=regions,
                reading_order=tuple(r.id for r in regions) if order is None else order,
            ),
        )
    )


#: Une colonne de trois paragraphes, et une seconde colonne d'un paragraphe.
_P1 = _region("p1", (100, 100, 400, 300))
_P2 = _region("p2", (100, 300, 400, 500))
_P3 = _region("p3", (100, 500, 400, 700))
_Q1 = _region("q1", (500, 100, 800, 300))
_COLUMN = _region("h", (100, 100, 400, 500))  # p1 + p2


def _counts(
    truth: CanonicalLayout, output: CanonicalLayout
) -> dict[str, tuple[int, int]]:
    return relation_counts(match_pages(truth, output, inherited=False))


def test_stacked_means_one_above_the_other_in_the_same_column() -> None:
    assert stacked((100, 100, 400, 300), (100, 300, 400, 500))
    assert stacked((100, 100, 400, 300), (250, 300, 700, 500))  # moitié de 300
    assert not stacked((100, 100, 400, 300), (500, 100, 800, 300))  # côte à côte
    assert not stacked((100, 100, 400, 300), (260, 300, 700, 500))  # 140 < 150


def test_two_following_paragraphs_of_one_column_are_an_allowable_merge() -> None:
    truth = _layout((_P1, _P2, _P3))
    counts = _counts(truth, _layout((_COLUMN,)))
    assert counts["region_merge_allowable_rate"] == (2, 3)
    assert counts["region_merge_rate"] == (0, 3)
    (page,) = match_pages(truth, _layout((_COLUMN,)), inherited=False)
    relations = page_relations(page)
    assert relations.allowable_merged == relations.merged == {0, 1}
    assert relations.allowable_merging == relations.merging == {0}


def test_paragraphs_of_two_articles_are_not_an_allowable_merge() -> None:
    """p1 clôt un article, p2 ouvre le suivant : la suite est rompue."""
    order = (
        OrderGroup(ordered=True, members=("p1",)),
        OrderGroup(ordered=True, members=("p2", "p3")),
    )
    counts = _counts(_layout((_P1, _P2, _P3), order), _layout((_COLUMN,)))
    assert counts["region_merge_rate"] == (2, 3)
    assert counts["region_merge_allowable_rate"] == (0, 3)


def test_paragraphs_that_do_not_follow_one_another_are_not_allowable() -> None:
    """Dans l'ordre p2, p3, p1 : p1 et p2 ne se suivent pas."""
    counts = _counts(_layout((_P1, _P2, _P3), ("p2", "p3", "p1")), _layout((_COLUMN,)))
    assert counts["region_merge_rate"] == (2, 3)


def test_an_unordered_group_or_a_region_the_order_omits_orders_nothing() -> None:
    unordered = (OrderGroup(ordered=False, members=("p1", "p2")), "p3")
    for order in (unordered, ("p2", "p3")):
        counts = _counts(_layout((_P1, _P2, _P3), order), _layout((_COLUMN,)))
        assert counts["region_merge_rate"] == (2, 3), order


def test_following_regions_side_by_side_are_not_an_allowable_merge() -> None:
    """p1 puis q1 se suivent (fin de colonne, haut de la suivante) mais sont côte à
    côte : les réunir mêle leurs lignes."""
    wide = _region("h", (100, 100, 800, 300))
    counts = _counts(_layout((_P1, _Q1)), _layout((wide,)))
    assert counts["region_merge_rate"] == (2, 2)
    assert counts["region_merge_allowable_rate"] == (0, 2)


def test_a_separator_between_two_paragraphs_does_not_break_the_sequence() -> None:
    rule = _region("filet", (100, 299, 400, 301), "SeparatorRegion")
    truth = _layout((_P1, rule, _P2), ("p1", "filet", "p2"))
    assert _counts(truth, _layout((_COLUMN,)))["region_merge_allowable_rate"] == (2, 2)


def test_one_bad_merge_makes_a_region_count_as_disrupted() -> None:
    """p2 est réuni à p1 (admissible) et, par une autre région, à q1 (non) : il
    compte avec les fusions qui brouillent la lecture."""
    truth = _layout((_P1, _P2, _Q1), ("p1", "p2", "q1"))
    p2_q1 = _region("k", (100, 100, 800, 500))
    counts = _counts(truth, _layout((_COLUMN, p2_q1)))
    assert counts["region_merge_rate"] == (3, 3)
    assert counts["region_merge_allowable_rate"] == (0, 3)


def test_a_horizontal_cut_is_an_allowable_split_a_vertical_one_is_not() -> None:
    truth = _layout((_COLUMN,))
    horizontal = _layout((_P1, _P2))
    vertical = _layout(
        (_region("g", (100, 100, 250, 500)), _region("d", (250, 100, 400, 500)))
    )
    assert _counts(truth, horizontal)["region_split_allowable_rate"] == (1, 1)
    assert _counts(truth, horizontal)["region_split_rate"] == (0, 1)
    assert _counts(truth, vertical)["region_split_rate"] == (1, 1)
    assert _counts(truth, vertical)["region_split_allowable_rate"] == (0, 1)


def test_a_flat_order_without_groups_is_one_sequence() -> None:
    """Un ALTO n'a qu'une suite à plat (l'ordre du fichier) : deux blocs voisins de
    la suite, empilés, réunis — admissible."""
    counts = _counts(_layout((_P1, _P2)), _layout((_COLUMN,)))
    assert counts["region_merge_allowable_rate"] == (2, 2)
