"""Appariement des lignes (QC segmentation, Q4, D-319).

Le moteur est l'appariement unique (K5) ; seule l'**admissibilité** change pour les
lignes : deux lignes sont candidates si elles se recouvrent sur au moins la moitié
de la plus petite hauteur **et** de la plus petite largeur — un critère indifférent
aux conventions (boîte ALTO large contre polygone serré d'un segmenteur), qui laisse
voir les coupures (une ligne en deux morceaux) et les fusions (deux colonnes, ou deux
lignes superposées, en une).
"""

from __future__ import annotations

import random

from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    Region,
)
from cinoc.evaluation.line_matching import lines_admissible, match_lines


def _line(x: int, y: int, w: int, h: int, text: str = "") -> Line:
    return Line(text=text, geometry=Geometry(bbox=BBox(x=x, y=y, width=w, height=h)))


def _poly_line(points: tuple[tuple[int, int], ...], text: str = "") -> Line:
    return Line(text=text, geometry=Geometry(polygon=points))


def _layout(*lines: Line, width: int = 1000, height: int = 1500) -> CanonicalLayout:
    region = Region(id="b1", lines=lines)
    page = LayoutPage(width=width, height=height, regions=(region,))
    return CanonicalLayout(pages=(page,))


def _match(ref: CanonicalLayout, hyp: CanonicalLayout):  # type: ignore[no-untyped-def]
    (page,) = match_lines(ref, hyp)
    return page


def test_admissibility_is_half_of_the_smaller_extent_on_both_axes() -> None:
    line = (100, 100, 900, 140)
    assert lines_admissible(line, (100, 120, 900, 160))  # moitié de la hauteur
    assert not lines_admissible(line, (100, 121, 900, 161))  # un peu moins
    assert lines_admissible(line, (100, 100, 300, 140))  # un morceau : sa largeur
    assert not lines_admissible(line, (899, 100, 1000, 140))  # 1 px sur 101


def test_a_wide_alto_box_and_a_tight_polygon_are_the_same_line() -> None:
    alto = _layout(_line(80, 90, 860, 60, "ligne"))
    tight = _layout(
        _poly_line(((100, 105), (900, 102), (900, 138), (100, 140)), "ligne")
    )
    page = _match(alto, tight)
    assert page.pairs == ((0, 0),)


def test_neighbouring_lines_are_not_confused() -> None:
    ref = _layout(*(_line(100, 100 + 50 * k, 800, 40) for k in range(5)))
    hyp = _layout(*(_line(95, 108 + 50 * k, 810, 44) for k in range(5)))
    page = _match(ref, hyp)
    assert page.pairs == tuple((k, k) for k in range(5))
    assert all(len(page.hyps_of(k)) == 1 for k in range(5))


def test_a_split_line_is_seen_from_the_reference_side() -> None:
    ref = _layout(_line(100, 100, 800, 40))
    hyp = _layout(_line(100, 100, 380, 40), _line(500, 100, 400, 40))
    page = _match(ref, hyp)
    assert len(page.pairs) == 1
    assert page.hyps_of(0) == (0, 1)


def test_two_columns_merged_into_one_line_are_seen_from_the_hypothesis_side() -> None:
    ref = _layout(_line(100, 100, 350, 40), _line(550, 100, 350, 40))
    hyp = _layout(_line(100, 100, 800, 40))
    page = _match(ref, hyp)
    assert len(page.pairs) == 1
    assert page.refs_of(0) == (0, 1)


def test_two_stacked_lines_merged_into_one_box() -> None:
    ref = _layout(_line(100, 100, 800, 40), _line(100, 145, 800, 40))
    hyp = _layout(_line(100, 100, 800, 85))
    assert _match(ref, hyp).refs_of(0) == (0, 1)


def test_scale_differences_are_neutral() -> None:
    ref = _layout(_line(100, 100, 800, 40), width=1000, height=1500)
    hyp = _layout(_line(200, 200, 1600, 80), width=2000, height=3000)
    assert _match(ref, hyp).pairs == ((0, 0),)


def test_lines_without_geometry_are_counted_apart() -> None:
    ref = _layout(_line(100, 100, 800, 40), Line(text="sans géométrie"))
    hyp = _layout(_line(100, 100, 800, 40))
    page = _match(ref, hyp)
    assert page.pairs == ((0, 0),)
    assert page.unlocalized_reference == 1 and page.unlocalized_hypothesis == 0


def test_the_matching_does_not_depend_on_declaration_order() -> None:
    ref_lines = [_line(100, 100 + 50 * k, 800, 40, f"r{k}") for k in range(8)]
    hyp_lines = [_line(100 + (k % 3), 102 + 50 * k, 790, 40, f"h{k}") for k in range(8)]
    hyp_lines.append(_line(100, 100, 400, 40, "morceau"))
    expected = {
        (ref_lines[i].text, hyp_lines[j].text)
        for i, j in _match(_layout(*ref_lines), _layout(*hyp_lines)).pairs
    }
    rng = random.Random(7)
    for _ in range(5):
        shuffled = hyp_lines[:]
        rng.shuffle(shuffled)
        page = _match(_layout(*ref_lines), _layout(*shuffled))
        got = {(page.ref_lines[i].text, page.hyp_lines[j].text) for i, j in page.pairs}
        assert got == expected


def test_reference_lines_remember_their_region() -> None:
    ref = CanonicalLayout(
        pages=(
            LayoutPage(
                width=1000,
                height=1500,
                regions=(
                    Region(id="a", lines=(_line(100, 100, 300, 40),)),
                    Region(id="b", lines=(_line(600, 100, 300, 40),)),
                ),
            ),
        )
    )
    page = _match(ref, _layout(_line(100, 100, 800, 40)))
    assert page.ref_regions == ("a", "b")


def test_slightly_skewed_lines_stay_matched_to_their_own_line() -> None:
    """Une page un peu de travers : le segmenteur rend des polygones inclinés
    (10 px de pente sur 800), la VT des boîtes droites ; chaque ligne garde la
    sienne, sans voisine candidate."""
    ref = _layout(*(_line(100, 100 + 50 * k, 800, 40) for k in range(6)))
    skewed = _layout(
        *(
            _poly_line(
                (
                    (100, 105 + 50 * k),
                    (900, 95 + 50 * k),
                    (900, 135 + 50 * k),
                    (100, 145 + 50 * k),
                )
            )
            for k in range(6)
        )
    )
    page = _match(ref, skewed)
    assert page.pairs == tuple((k, k) for k in range(6))
    assert page.admissible == page.pairs


def _blocks(
    *blocks: tuple[tuple[int, int, int, int], tuple[Line, ...]],
) -> CanonicalLayout:
    regions = tuple(
        Region(
            id=f"b{k}",
            geometry=Geometry(bbox=BBox(x=x, y=y, width=w, height=h)),
            lines=lines,
        )
        for k, ((x, y, w, h), lines) in enumerate(blocks)
    )
    return CanonicalLayout(
        pages=(LayoutPage(width=1000, height=1500, regions=regions),)
    )


def test_output_lines_outside_every_ground_truth_block_are_set_apart() -> None:
    """Une VT ne juge que l'intérieur de ses blocs (Q3) : une ligne de la sortie dans
    la marge n'est ni appariée ni en trop, elle est comptée à part."""
    text = _line(100, 100, 800, 40)
    ref = _blocks(((90, 90, 820, 60), (text,)))
    hyp = _layout(text, _line(100, 1400, 800, 40), _line(905, 100, 80, 40))
    page = _match(ref, hyp)
    assert page.pairs == ((0, 0),)
    assert len(page.hyp_lines) == 1
    assert page.outside_reference == 2


def test_a_line_half_inside_a_block_is_inside() -> None:
    ref = _blocks(((100, 100, 400, 60), (_line(100, 110, 400, 40),)))
    hyp = _layout(_line(100, 110, 800, 40))  # la moitié de son aire dans le bloc
    assert _match(ref, hyp).outside_reference == 0


def test_without_located_blocks_nothing_is_set_apart() -> None:
    ref = _layout(_line(100, 100, 800, 40))  # région sans géométrie
    hyp = _layout(_line(100, 100, 800, 40), _line(100, 1400, 800, 40))
    page = _match(ref, hyp)
    assert page.outside_reference == 0 and len(page.hyp_lines) == 2


def _typed(kind: str, box: tuple[int, int, int, int], text: str = "") -> Region:
    x, y, w, h = box
    return Region(
        id=kind,
        region_type=kind,
        geometry=Geometry(bbox=BBox(x=x, y=y, width=w, height=h)),
        lines=(Line(text=text),) if text else (),
    )


def _page(*regions: Region) -> CanonicalLayout:
    return CanonicalLayout(
        pages=(LayoutPage(width=1000, height=1500, regions=regions),)
    )


_PARAGRAPH = _typed("paragraph", (100, 100, 800, 200), "un article")


def test_a_block_the_ground_truth_leaves_untranscribed_judges_nothing() -> None:
    """Un tableau délimité sans son texte (D-341) : la sortie qui le lit n'invente
    rien. La ligne localisée et le bloc sans lignes suivent la même règle."""
    ref = _page(_PARAGRAPH, _typed("TableRegion", (100, 400, 800, 600)))
    read = _page(_PARAGRAPH, _typed("t", (100, 400, 800, 600), "Rente 3 0/0 98 25"))
    assert [text for text, _ in _match(ref, read).hyp_texts] == ["un article"]
    page = _match(ref, _layout(_line(120, 420, 300, 40, "Rente 3 0/0")))
    assert (page.outside_reference, page.hyp_lines) == (1, ())


def test_text_read_in_an_illustration_is_still_judged() -> None:
    ref = _page(_PARAGRAPH, _typed("ImageRegion", (100, 400, 800, 600)))
    page = _match(ref, _layout(_line(120, 420, 300, 40, "bruit")))
    assert (page.outside_reference, len(page.hyp_lines)) == (0, 1)


def test_a_ground_truth_without_any_text_still_judges_its_blocks() -> None:
    """Une VT de segmentation seule ne transcrit rien : ses blocs ne disent rien de
    moins que les autres, leurs lignes restent jugées."""
    ref = _page(_typed("paragraph", (100, 100, 800, 200)))
    page = _match(ref, _layout(_line(120, 120, 300, 40, "texte")))
    assert (page.outside_reference, len(page.hyp_lines)) == (0, 1)


def test_an_output_block_mixing_both_stays_judged() -> None:
    """Article et tableau fusionnés en un bloc : il recouvre l'article, son texte
    reste jugé — l'écarter ferait passer l'article pour manqué."""
    ref = _page(_PARAGRAPH, _typed("TableRegion", (100, 300, 800, 900)))
    merged = _page(_typed("b", (100, 100, 800, 1100), "un article Rente 3 0/0"))
    assert len(_match(ref, merged).hyp_texts) == 1
