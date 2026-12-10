"""La mise en page dessinée page par page (D-400) : ce que le rapport dessine est
ce que les métriques ont mesuré — même bijection, mêmes fusions et découpages —,
avec le type déclaré de chaque région et l'ordre de lecture et ses groupes."""

from __future__ import annotations

from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    OrderGroup,
    Region,
)
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.layout_views import (
    FRAME,
    LAYOUT_VIEW_PAGES,
    TRUTH,
    LayoutViewsCollector,
)
from cinoc.evaluation.qc_payloads import (
    LayoutViewsPayload,
    OutlineGroup,
    TypeAgreement,
)
from cinoc.evaluation.regions import match_pages, page_relations, relation_counts


def _region(
    rid: str, kind: str | None, box: tuple[int, int, int, int], text: str = ""
) -> Region:
    x0, y0, x1, y1 = box
    lines = (
        (
            Line(
                text=text,
                geometry=Geometry(bbox=BBox(x=x0, y=y0, width=x1 - x0, height=10)),
            ),
        )
        if text
        else ()
    )
    return Region(
        id=rid,
        region_type=kind,
        geometry=Geometry(bbox=BBox(x=x0, y=y0, width=x1 - x0, height=y1 - y0)),
        lines=lines,
    )


def _layout(
    *regions: Region,
    order: tuple[str | OrderGroup, ...] = (),
    width: int = 2000,
    height: int = 3000,
) -> CanonicalLayout:
    return CanonicalLayout(
        pages=(
            LayoutPage(
                width=width, height=height, regions=regions, reading_order=order
            ),
        )
    )


#: La VT : un titre, deux paragraphes côte à côte (un article ordonné), une
#: colonne isolée et un numéro de page, sous une racine non ordonnée.
TRUTH_LAYOUT = _layout(
    _region("t", "heading", (100, 100, 1900, 300), "JAURÈS ASSASSINÉ"),
    _region("p1", "paragraph", (100, 400, 900, 1400), "Jaurès est mort"),
    _region("p2", "paragraph", (1000, 400, 1900, 1400), "Il a été tué"),
    _region("c", "paragraph", (100, 1500, 900, 2900), "Ce n'est pas"),
    _region("n", "page-number", (1800, 2950, 1900, 2990), "1"),
    order=(
        OrderGroup(
            ordered=False,
            members=(
                OrderGroup(ordered=True, members=("t", "p1", "p2")),
                "c",
            ),
        ),
    ),
)

#: La sortie : le titre juste (mais typé paragraphe), les deux paragraphes en un
#: seul bloc, la colonne coupée en deux, le numéro oublié, un bloc hors de la VT.
#: Aucune de ces boîtes n'atteint l'IoU 1/2 avec une région de la VT, sauf le titre.
OUTPUT_LAYOUT = _layout(
    _region("a", "paragraph", (110, 110, 1890, 290)),
    _region("b", "paragraph", (100, 400, 1950, 1400)),
    _region("c1", "paragraph", (100, 1500, 900, 2180)),
    _region("c2", "paragraph", (100, 2220, 900, 2900)),
    _region("x", "picture", (1950, 10, 1990, 60)),
    order=("a", "b", "c1", "c2", "x"),
)


def _context(hypothesis: CanonicalLayout, *, inherited: bool = False) -> DocContext:
    return DocContext(
        document_id="d", reference=TRUTH_LAYOUT, hypothesis=hypothesis,
        inherited=inherited,
    )  # fmt: skip


def _payload(collector: LayoutViewsCollector) -> LayoutViewsPayload:
    analysis = collector.build("structure")
    assert analysis is not None
    assert isinstance(analysis.payload, LayoutViewsPayload)
    return analysis.payload


def test_the_drawing_uses_the_relations_the_metrics_count() -> None:
    page = match_pages(TRUTH_LAYOUT, OUTPUT_LAYOUT, inherited=False)[0]
    relations = page_relations(page)
    assert relations.merged == {1, 2}
    assert relations.split == {3}
    assert relations.merging == {1}
    assert relations.fragments == {2, 3}
    # les paragraphes réunis sont côte à côte : fusion qui mêle les textes ; la
    # colonne est coupée à l'horizontale : découpage admissible (D-402)
    assert relations.allowable_merged == set() and relations.allowable_split == {3}
    assert relations.allowable_fragments == {2, 3}
    counts = relation_counts([page])
    assert counts["region_merge_rate"] == (2, relations.healthy)
    assert counts["region_split_rate"] == (0, relations.healthy)
    assert counts["region_split_allowable_rate"] == (1, relations.healthy)


def test_each_region_carries_its_type_status_and_pair() -> None:
    collector = LayoutViewsCollector()
    collector.observe("seg", "d1", _context(OUTPUT_LAYOUT))
    (page,) = _payload(collector).pages
    truth, output = page.layers
    assert truth.name == TRUTH and output.name == "seg"
    assert truth.categories == (
        "title",
        "main_text",
        "main_text",
        "main_text",
        "page_number",
    )
    assert truth.excerpts[0] == "JAURÈS ASSASSINÉ"
    # vue par la sortie : titre apparié, deux paragraphes côte à côte fusionnés,
    # colonne coupée à l'horizontale (admissible), numéro manqué
    assert output.truth_status == "afftm"
    assert output.status == "aftte"
    assert output.pairs == (0, -1, -1, -1, -1)
    assert output.categories[4] == "illustration"
    assert truth.typed and output.typed
    assert not output.excerpts


def test_boxes_keep_the_proportions_of_each_page() -> None:
    collector = LayoutViewsCollector()
    collector.observe("seg", "d1", _context(OUTPUT_LAYOUT))
    truth = _payload(collector).pages[0].layers[0]
    assert truth.height == 3000 * FRAME // 2000
    assert truth.boxes[0] == (50, 50, 950, 150)


def test_the_logical_structure_keeps_articles_and_order() -> None:
    collector = LayoutViewsCollector()
    collector.observe("seg", "d1", _context(OUTPUT_LAYOUT))
    truth, output = _payload(collector).pages[0].layers
    # la racine non ordonnée réunit l'article (ordonné) et la colonne ; le
    # numéro, que l'ordre ne nomme pas, n'est ordonné avec rien
    assert truth.outline == (
        OutlineGroup(
            ordered=False,
            members=(OutlineGroup(ordered=True, members=(0, 1, 2)), 3),
        ),
        OutlineGroup(ordered=False, members=(4,)),
    )
    assert output.outline == (0, 1, 2, 3, 4)


def test_types_of_pairs_are_counted_on_every_page() -> None:
    collector = LayoutViewsCollector()
    collector.observe("seg", "d1", _context(OUTPUT_LAYOUT))
    collector.observe("seg", "d2", _context(OUTPUT_LAYOUT))
    assert _payload(collector).types == (
        TypeAgreement(pipeline="seg", truth="title", output="main_text", count=2),
    )


def test_an_inherited_layout_is_not_drawn() -> None:
    collector = LayoutViewsCollector()
    collector.observe("vv", "d1", _context(TRUTH_LAYOUT, inherited=True))
    assert collector.build("structure") is None


def test_an_untyped_output_says_so() -> None:
    """Distinguer le texte d'une illustration n'est pas de l'OLR."""
    untyped = _layout(
        _region("a", None, (110, 110, 1890, 290)),
        _region("b", "ImageRegion", (100, 1500, 900, 2900)),
    )
    collector = LayoutViewsCollector()
    collector.observe("tess", "d1", _context(untyped))
    output = _payload(collector).pages[0].layers[1]
    assert output.categories == ("untyped", "illustration")
    assert not output.typed


def test_the_worst_pages_are_kept_first() -> None:
    collector = LayoutViewsCollector()
    for k in range(LAYOUT_VIEW_PAGES + 2):
        good = k >= 2  # d00, d01 : sortie vide, les pires
        collector.observe(
            "seg", f"d{k:02d}", _context(TRUTH_LAYOUT if good else _layout())
        )
    payload = _payload(collector)
    kept = [p.document_id for p in payload.pages]
    assert len(kept) == LAYOUT_VIEW_PAGES and payload.omitted == 2
    assert {"d00", "d01"} <= set(kept)
