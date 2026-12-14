"""La mise en page dessinée page par page : vérité terrain et sorties, leurs types,
leurs erreurs, leur ordre de lecture (D-400) — couche 3.

Le rapport ne lit que le ``RunResult`` : pour dessiner, sur l'image d'une page, les
régions de la vérité terrain et celles de chaque pipeline, il faut que leur
géométrie y soit. Ce collecteur l'y met, pendant la notation de la vue
``structure`` : il voit la **même** paire (référence, hypothésis) que les
métriques — zones exclues retirées, mise en page préparée —, et la même
bijection (:func:`~cinoc.evaluation.regions.match_pages`) et les mêmes relations
(:func:`~cinoc.evaluation.regions.page_relations`) colorent chaque région : le
dessin et les chiffres ne peuvent pas se contredire.

Pour chaque région localisée : sa boîte, ramenée à une largeur de :data:`FRAME`
par les dimensions déclarées de **sa** page (proportions gardées : les calques
d'une même page se superposent quelle que soit leur unité) ; son type, ramené au
vocabulaire commun (``region_types``) ; pour une sortie, son statut et sa paire ;
pour la vérité terrain, le début de son texte. L'ordre de lecture est gardé avec
ses groupes (les articles d'un PAGE) : la **description logique** de la page.

Bornes : la première page de chaque document seulement ; au plus
:data:`LAYOUT_VIEW_PAGES` pages, les moins bien segmentées d'abord (accord moyen
des pipelines le plus bas, puis l'identifiant) ; au plus :data:`MAX_REGIONS`
régions par calque. Une sortie qui **hérite** de la vérité terrain (sa chaîne en a
consommé les octets, ``DocContext.inherited``) n'est pas dessinée : elle n'est pas
une segmentation. La typologie des paires (``types``), elle, porte sur toutes les
pages.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

from cinoc.domain.layout import CanonicalLayout, LayoutPage, OrderGroup, Region
from cinoc.evaluation.analysis import Analysis
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.matching import intersection
from cinoc.evaluation.qc_payloads import (
    LayoutLayerView,
    LayoutPageView,
    LayoutViewsPayload,
    OutlineGroup,
    TypeAgreement,
)
from cinoc.evaluation.region_types import CATEGORIES, region_category
from cinoc.evaluation.regions import (
    PageMatch,
    localized_regions,
    match_pages,
    page_relations,
    region_text,
)
from cinoc.formats._geometry import geometry_box
from cinoc.formats.layout_text import reading_sequence, region_units

#: Pages dessinées au plus, régions par calque au plus, largeur du repère commun,
#: caractères gardés du texte de chaque région de la vérité terrain.
LAYOUT_VIEW_PAGES = 60
MAX_REGIONS = 1000
FRAME = 1000
EXCERPT = 48

#: Le nom du calque de la vérité terrain.
TRUTH = "truth"

#: Les types d'une zone de **texte** : une sortie qui en déclare au moins un fait de
#: l'OLR (``typed``). Distinguer un bloc de texte d'une illustration, ce que fait
#: tout ALTO, n'en est pas.
TEXT_TYPES = frozenset(
    {
        "main_text",
        "title",
        "running_title",
        "page_number",
        "note",
        "caption",
        "signature",
        "advertisement",
    }
)


def _boxes(
    regions: tuple[Region, ...], page: LayoutPage
) -> tuple[tuple[int, int, int, int], ...]:
    """Les boîtes de ``regions`` (localisées : elles sont appariables) dans le
    repère de largeur :data:`FRAME`."""
    width = page.width or 1
    out = []
    for region in regions:
        x0, y0, x1, y1 = geometry_box(region.geometry) or (0, 0, 0, 0)
        out.append(
            (
                int(x0 * FRAME // width),
                int(y0 * FRAME // width),
                int(x1 * FRAME // width),
                int(y1 * FRAME // width),
            )
        )
    return tuple(out)


def reading_outline(
    page: LayoutPage, regions: tuple[Region, ...]
) -> tuple[int | OutlineGroup, ...]:
    """L'ordre de lecture de ``page`` sur les indices de ``regions`` : les groupes
    déclarés gardés (un article), les membres d'un groupe non ordonné rangés comme
    la linéarisation de lecture des métriques les range ; une région que l'ordre ne
    nomme pas n'est ordonnée avec aucune autre (comme pour ``reading_order_tau``) :
    elles ferment la racine, dans un groupe non ordonné."""
    index = {id(region): k for k, region in enumerate(regions)}
    sequence, _ = reading_sequence(page)
    rank = {id(region): k for k, region in enumerate(sequence)}
    by_id: dict[str, Region] = {}
    stack = list(page.regions)
    while stack:
        region = stack.pop()
        by_id.setdefault(region.id, region)
        stack.extend(region.regions)
    placed: set[int] = set()

    def first(item: int | OutlineGroup) -> int:
        if isinstance(item, int):
            return rank.get(id(regions[item]), len(rank))
        return min((first(m) for m in item.members), default=len(rank))

    def walk(element: str | OrderGroup) -> list[int | OutlineGroup]:
        if isinstance(element, str):
            region = by_id.get(element)
            units = [] if region is None else list(region_units(region))
            found = [
                index[id(u)] for u in units if id(u) in index and id(u) not in placed
            ]
            placed.update(id(regions[k]) for k in found)
            return list(found)
        members = [m for child in element.members for m in walk(child)]
        if not members:
            return []
        if not element.ordered:
            members.sort(key=first)
        return [OutlineGroup(ordered=element.ordered, members=tuple(members))]

    root: list[int | OutlineGroup] = [
        m for element in page.reading_order for m in walk(element)
    ]
    unnamed = sorted(
        (k for k, region in enumerate(regions) if id(region) not in placed),
        key=lambda k: rank.get(id(regions[k]), len(rank)),
    )
    if unnamed:
        root.append(OutlineGroup(ordered=False, members=tuple(unnamed)))
    return tuple(root)


def _excerpt(region: Region) -> str:
    text = " ".join((region_text(region) or "").split())
    return text if len(text) <= EXCERPT else text[: EXCERPT - 1] + "…"


def _layer(
    name: str,
    page: LayoutPage,
    regions: tuple[Region, ...],
    *,
    status: str = "",
    pairs: tuple[int, ...] = (),
    truth_status: str = "",
    excerpts: bool = False,
) -> LayoutLayerView:
    kept = regions[:MAX_REGIONS]
    categories = tuple(region_category(r.region_type) for r in kept)
    width = page.width or 1
    return LayoutLayerView(
        name=name,
        height=max(1, (page.height or 1) * FRAME // width),
        boxes=_boxes(kept, page),
        categories=categories,
        status=status[:MAX_REGIONS],
        pairs=pairs[:MAX_REGIONS],
        truth_status=truth_status[:MAX_REGIONS],
        excerpts=tuple(_excerpt(r) for r in kept) if excerpts else (),
        outline=reading_outline(page, kept),
        typed=any(c in TEXT_TYPES for c in categories),
        truncated=len(regions) > MAX_REGIONS,
    )


def zone_statuses(page: PageMatch) -> tuple[str, tuple[int, ...], str]:
    """``(status, pairs, truth_status)`` d'une sortie (voir ``LayoutLayerView``)."""
    relations = page_relations(page)
    paired_ref = dict(page.pairs)
    paired_hyp = {j: i for i, j in page.pairs}
    truth = []
    for i, box in enumerate(page.ref_boxes):
        covered = sum(intersection(box, other) for other in page.hyp_boxes)
        if i in relations.merged - relations.allowable_merged:
            truth.append("f")
        elif i in relations.split - relations.allowable_split:
            truth.append("d")
        elif i in relations.allowable_merged:
            truth.append("c")
        elif i in relations.allowable_split:
            truth.append("t")
        elif i in paired_ref:
            truth.append("a")
        elif 2 * covered < _area(box):
            truth.append("m")
        else:
            truth.append("i")
    out = []
    for j, box in enumerate(page.hyp_boxes):
        on_truth = sum(intersection(box, other) for other in page.ref_boxes)
        if j in relations.merging - relations.allowable_merging:
            out.append("f")
        elif j in relations.fragments - relations.allowable_fragments:
            out.append("d")
        elif j in relations.allowable_merging:
            out.append("c")
        elif j in relations.allowable_fragments:
            out.append("t")
        elif j in paired_hyp:
            out.append("a")
        elif 2 * on_truth < _area(box):
            out.append("e")
        else:
            out.append("i")
    pairs = tuple(paired_hyp.get(j, -1) for j in range(len(page.hyp_boxes)))
    return "".join(out), pairs, "".join(truth)


def _area(box: tuple[int, int, int, int]) -> int:
    return (box[2] - box[0]) * (box[3] - box[1])


def unscored_page(
    document_id: str, layouts: Iterable[tuple[str, LayoutPage]]
) -> LayoutPageView:
    """Des découpages d'une page **sans vérité terrain** (``cinoc inspect``, D-419) :
    un calque par ``(nom, page)``, dans l'ordre donné, avec le début du texte de
    chaque zone. Aucun statut : rien n'est apparié, rien n'est noté. Le nom
    :data:`TRUTH` est réservé, et la page doit porter ses dimensions."""
    layers = []
    for name, page in layouts:
        if name == TRUTH:
            raise ValueError(f"{TRUTH!r} est réservé au calque de la vérité terrain.")
        if not page.width or not page.height:
            raise ValueError(f"{name} : page sans dimensions.")
        layers.append(_layer(name, page, localized_regions(page), excerpts=True))
    return LayoutPageView(document_id=document_id, layers=tuple(layers))


class LayoutViewsCollector:
    """Accumule, par document, le calque de la vérité terrain et celui de chaque
    pipeline, et la typologie des paires ; ``build`` →
    :class:`~cinoc.evaluation.qc_payloads.LayoutViewsPayload`."""

    def __init__(self) -> None:
        self._truth: dict[str, LayoutLayerView] = {}
        self._layers: dict[str, dict[str, LayoutLayerView]] = {}
        self._agreement: dict[str, list[float]] = {}
        self._types: Counter[tuple[str, str, str]] = Counter()

    def observe(self, pipeline: str, document_id: str, context: DocContext) -> None:
        reference, hypothesis = context.reference, context.hypothesis
        if context.inherited or not isinstance(reference, CanonicalLayout):
            return
        if not isinstance(hypothesis, CanonicalLayout):
            return
        pages = match_pages(reference, hypothesis, inherited=False)
        for page in pages:
            for i, j in page.pairs:
                truth = region_category(page.refs[i].region_type)
                output = region_category(page.hyps[j].region_type)
                self._types[(pipeline, truth, output)] += 1
        ref_page = pages[0].ref_page if pages else None
        if ref_page is None or not ref_page.width:
            return
        first = pages[0]
        if document_id not in self._truth:
            self._truth[document_id] = _layer(
                TRUTH, ref_page, first.refs, excerpts=True
            )
        hyp_page = first.hyp_page
        if hyp_page is None or not hyp_page.width:
            hyp_page = ref_page.model_copy(update={"regions": (), "reading_order": ()})
        status, pairs, truth_status = zone_statuses(first)
        self._layers.setdefault(document_id, {})[pipeline] = _layer(
            pipeline,
            hyp_page,
            first.hyps,
            status=status,
            pairs=pairs,
            truth_status=truth_status,
        )
        units = len(first.refs) + len(first.hyps)
        self._agreement.setdefault(document_id, []).append(
            2 * len(first.pairs) / units if units else 1.0
        )

    def build(self, view: str) -> Analysis | None:
        if not self._truth and not self._types:
            return None
        ranked = sorted(
            self._truth,
            key=lambda d: (sum(self._agreement[d]) / len(self._agreement[d]), d),
        )
        kept = sorted(ranked[:LAYOUT_VIEW_PAGES])
        pages = tuple(
            LayoutPageView(
                document_id=document_id,
                layers=(self._truth[document_id],)
                + tuple(
                    layer for _, layer in sorted(self._layers[document_id].items())
                ),
            )
            for document_id in kept
        )
        order = {category: k for k, category in enumerate(CATEGORIES)}
        types = tuple(
            TypeAgreement(pipeline=p, truth=t, output=o, count=n)
            for (p, t, o), n in sorted(
                self._types.items(),
                key=lambda kv: (kv[0][0], order[kv[0][1]], order[kv[0][2]]),
            )
        )
        return Analysis(
            scope="corpus",
            view=view,
            payload=LayoutViewsPayload(
                pages=pages, omitted=len(ranked) - len(kept), types=types
            ),
        )


__all__ = [
    "FRAME",
    "LAYOUT_VIEW_PAGES",
    "MAX_REGIONS",
    "TEXT_TYPES",
    "TRUTH",
    "LayoutViewsCollector",
    "reading_outline",
    "unscored_page",
    "zone_statuses",
]
