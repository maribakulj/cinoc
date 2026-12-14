"""La structure d'une unité, rangée pour l'index (couche 6, I4, D-427).

Le rapport dessine au plus :data:`~cinoc.evaluation.layout_views.LAYOUT_VIEW_PAGES`
pages, la première de chaque document ; l'index range **toutes** les pages de
toutes les unités notées en mise en page, sans plafond. Ce module tire, du contexte
même des métriques (``DocContext``), deux sortes d'enregistrements :

- les **zones** de la VT et de la sortie : boîte dans le repère de **sa** page,
  dimensions de cette page, catégorie commune (``region_types``), statut — celui que
  le rapport dessine (``layout_views.zone_statuses``, sur la même bijection
  ``regions.match_pages`` que ``region_detection``) —, paire, catégorie de la paire,
  rang dans l'ordre de lecture et groupe logique (``layout_views.reading_outline``) ;
- les **événements de lignes** de ``structure_events`` (manquée, coupée, fusionnée,
  traversée côté VT ; traversante, parasite côté sortie), chacun avec sa ligne, sa
  boîte et, côté VT, sa région et son nombre de caractères.

Il assemble ce que calcule la couche ``evaluation``, sans rien mesurer de neuf, comme
``_indexed_unit`` pour les occurrences ; leurs comptes retombent sur les
statistiques publiées (H1, ``app.structure_index``).
"""

from __future__ import annotations

from collections.abc import Iterator

from cinoc.adapters.storage.structure_index_store import (
    LineEventRecord,
    Side,
    ZoneRecord,
)
from cinoc.app._indexed_unit import UnitKey
from cinoc.domain.layout import CanonicalLayout, LayoutPage, Line, Region
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.layout_views import reading_outline, zone_statuses
from cinoc.evaluation.line_matching import match_lines
from cinoc.evaluation.qc_payloads import OutlineGroup
from cinoc.evaluation.region_types import region_category
from cinoc.evaluation.regions import match_pages
from cinoc.evaluation.structure_events import line_events
from cinoc.formats._geometry import geometry_box

#: Le statut d'une zone, en clair (les lettres de ``LayoutLayerView``).
ZONE_STATUSES = {
    "a": "matched",
    "f": "merge",
    "d": "split",
    "c": "merge_allowable",
    "t": "split_allowable",
    "i": "imprecise",
    "e": "spurious",
    "m": "missed",
}

#: Les événements de lignes, et leur côté.
LINE_EVENTS: dict[str, Side] = {
    "missed": "truth",
    "split": "truth",
    "merged": "truth",
    "crossed": "truth",
    "crossing": "output",
    "spurious": "output",
}

#: Un côté d'une page appariée : nom, zones, page, statuts, paire, zones d'en face.
_Layer = tuple[
    Side, tuple[Region, ...], LayoutPage | None, str, dict[int, int], tuple[Region, ...]
]


def _layouts(context: DocContext) -> tuple[CanonicalLayout, CanonicalLayout] | None:
    ref, hyp = context.reference, context.hypothesis
    if isinstance(ref, CanonicalLayout) and isinstance(hyp, CanonicalLayout):
        return ref, hyp
    return None


def _rank(layout: CanonicalLayout, page: LayoutPage | None) -> int | None:
    return next((k for k, p in enumerate(layout.pages, 1) if p is page), None)


def _box(element: Region | Line) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = geometry_box(element.geometry) or (0, 0, 0, 0)
    return int(x0), int(y0), int(x1), int(y1)


def _reading(
    page: LayoutPage | None, regions: tuple[Region, ...]
) -> dict[int, tuple[int, str]]:
    """Indice de zone → (rang de lecture à partir de 1, chemin de son groupe)."""
    if page is None:
        return {}
    out: dict[int, tuple[int, str]] = {}

    def walk(items: tuple[int | OutlineGroup, ...], path: str) -> None:
        for k, item in enumerate(items, start=1):
            if isinstance(item, int):
                out[item] = (len(out) + 1, path)
            else:
                walk(item.members, f"{path}.{k}" if path else str(k))

    walk(reading_outline(page, regions), "")
    return out


def zone_rows(key: UnitKey, context: DocContext) -> tuple[ZoneRecord, ...]:
    """Les zones de toutes les pages mesurables de l'unité ``key`` (vide sous
    filiation : une sortie qui hérite de la VT n'est pas une segmentation)."""
    layouts = _layouts(context)
    if layouts is None or context.inherited:
        return ()
    reference, hypothesis = layouts
    rows: list[ZoneRecord] = []
    for match in match_pages(reference, hypothesis, inherited=False):
        page = _rank(reference, match.ref_page) or _rank(hypothesis, match.hyp_page)
        status, _, truth_status = zone_statuses(match)
        truth_of = {j: i for i, j in match.pairs}
        output_of = dict(match.pairs)
        layers: tuple[_Layer, ...] = (
            ("truth", match.refs, match.ref_page, truth_status, output_of, match.hyps),
            ("output", match.hyps, match.hyp_page, status, truth_of, match.refs),
        )
        for side, regions, layout_page, statuses, partner, other in layers:
            reading = _reading(layout_page, regions)
            width = (layout_page.width or 0) if layout_page is not None else 0
            height = (layout_page.height or 0) if layout_page is not None else 0
            for k, region in enumerate(regions):
                j = partner.get(k)
                own = region_category(region.region_type)
                theirs = None if j is None else region_category(other[j].region_type)
                rank, group = reading.get(k, (None, ""))
                x0, y0, x1, y1 = _box(region)
                rows.append(
                    ZoneRecord(
                        *key,
                        page=page or 0,
                        side=side,
                        zone=k + 1,
                        x0=x0, y0=y0, x1=x1, y1=y1,
                        page_width=width,
                        page_height=height,
                        status=ZONE_STATUSES[statuses[k]],
                        pair=None if j is None else j + 1,
                        truth_category=own if side == "truth" else theirs,
                        output_category=theirs if side == "truth" else own,
                        reading=rank,
                        group=group,
                    )  # fmt: skip
                )
    return tuple(rows)


def line_event_rows(key: UnitKey, context: DocContext) -> tuple[LineEventRecord, ...]:
    """Les événements de lignes de toutes les pages de l'unité ``key``."""
    layouts = _layouts(context)
    if layouts is None:
        return ()
    reference, hypothesis = layouts
    return tuple(_events(key, reference, hypothesis))


def _events(
    key: UnitKey, reference: CanonicalLayout, hypothesis: CanonicalLayout
) -> Iterator[LineEventRecord]:
    for rank, match in enumerate(match_lines(reference, hypothesis), start=1):
        events = line_events(match)
        sides = {
            "truth": (match.ref_lines, _page(reference, rank)),
            "output": (match.hyp_lines, _page(hypothesis, rank)),
        }
        found: dict[str, frozenset[int]] = {
            "missed": events.missed,
            "split": events.split,
            "merged": events.merged,
            "crossed": events.crossed,
            "crossing": events.crossing,
            "spurious": events.spurious,
        }
        for event, side in LINE_EVENTS.items():
            lines, (width, height) = sides[side]
            for i in sorted(found[event]):
                line = lines[i]
                x0, y0, x1, y1 = _box(line)
                yield LineEventRecord(
                    *key,
                    page=rank,
                    side=side,
                    line=i + 1,
                    event=event,
                    region=match.ref_regions[i] if side == "truth" else None,
                    chars=len(line.text),
                    x0=x0, y0=y0, x1=x1, y1=y1,
                    page_width=width,
                    page_height=height,
                )  # fmt: skip


def _page(layout: CanonicalLayout, rank: int) -> tuple[int, int]:
    if rank > len(layout.pages):
        return 0, 0
    page = layout.pages[rank - 1]
    return page.width or 0, page.height or 0


__all__ = ["LINE_EVENTS", "ZONE_STATUSES", "line_event_rows", "zone_rows"]
