"""Retirer d'une mise en page ce que couvrent les zones exclues de sa VT (QC
segmentation, Q3b, D-322) — couche 3.

Appliqué **aux deux côtés** — la vérité terrain et la sortie notée — avant toute
métrique de structure : ce que le producteur de la VT a laissé de côté n'est ni
manqué ni en trop. Les zones sont dans le repère de la VT
(:class:`~cinoc.formats.exclusions.ExclusionZones`) ; chaque page y est ramenée par
le repère commun des régions (entiers, aucune division).

Un élément est **dans** les zones quand la moitié au moins de son aire les recouvre
(la règle de la restriction aux blocs, Q3a) :

- une **région feuille** localisée dans les zones sort, avec ses lignes, et son id
  sort de l'ordre de lecture ;
- une **ligne** localisée dans les zones sort de sa région ;
- un élément sans géométrie reste : on ne sait pas où il est.
"""

from __future__ import annotations

from cinoc.domain.layout import (
    CanonicalLayout,
    Geometry,
    OrderGroup,
    Region,
)
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.matching import Box, common_factors, intersection, scale
from cinoc.formats._geometry import geometry_box
from cinoc.formats.exclusions import ExclusionsError, ExclusionZones, read_exclusions


def _covered(
    geometry: Geometry | None, factors: tuple[int, int], zones: list[Box]
) -> bool:
    box = scale(geometry_box(geometry), *factors)
    if box is None:
        return False
    area = (box[2] - box[0]) * (box[3] - box[1])
    return area > 0 and 2 * sum(intersection(box, zone) for zone in zones) >= area


def _region(
    region: Region, factors: tuple[int, int], zones: list[Box], removed: set[str]
) -> Region | None:
    if not region.regions and _covered(region.geometry, factors, zones):
        removed.add(region.id)
        return None
    children = []
    for child in region.regions:
        kept = _region(child, factors, zones, removed)
        if kept is not None:
            children.append(kept)
    lines = tuple(
        line for line in region.lines if not _covered(line.geometry, factors, zones)
    )
    return region.model_copy(update={"regions": tuple(children), "lines": lines})


def _order(
    elements: tuple[str | OrderGroup, ...], removed: set[str]
) -> tuple[str | OrderGroup, ...]:
    out: list[str | OrderGroup] = []
    for element in elements:
        if isinstance(element, OrderGroup):
            members = _order(element.members, removed)
            if members:
                out.append(element.model_copy(update={"members": members}))
        elif element not in removed:
            out.append(element)
    return tuple(out)


def apply_exclusions(layout: CanonicalLayout, zones: ExclusionZones) -> CanonicalLayout:
    """``layout`` sans ce que couvrent ``zones`` (voir le module). Le fichier décrit
    **une** page : une mise en page de plusieurs pages est refusée."""
    if len(layout.pages) > 1:
        raise EvaluationError(
            f"zones exclues : elles décrivent une page, la mise en page en a "
            f"{len(layout.pages)}."
        )
    if not layout.pages or not zones.zones:
        return layout
    page = layout.pages[0]
    if not page.width or not page.height or page.width < 1 or page.height < 1:
        # Sans repère, rien ne se situe : rien n'est retiré (la page est déjà hors
        # de la mesure de structure, ``unlocalized_*``).
        return layout
    zone_f, page_f = common_factors(
        (zones.width, zones.height), (page.width, page.height)
    )
    boxes = [b for b in (scale(z, *zone_f) for z in zones.boxes()) if b is not None]
    removed: set[str] = set()
    regions = []
    for region in page.regions:
        kept = _region(region, page_f, boxes, removed)
        if kept is not None:
            regions.append(kept)
    filtered = page.model_copy(
        update={
            "regions": tuple(regions),
            "reading_order": _order(page.reading_order, removed),
        }
    )
    return layout.model_copy(update={"pages": (filtered,)})


def zones_of(uri: str | None) -> ExclusionZones | None:
    """Les zones déclarées par une VT (``GroundTruthRef.exclusions``) ; un fichier
    illisible est une :class:`EvaluationError` — la VT devient illisible, jamais
    mesurée comme si de rien n'était."""
    if uri is None:
        return None
    try:
        return read_exclusions(uri)
    except ExclusionsError as exc:
        raise EvaluationError(str(exc)) from exc


def without_zones(representation: object, zones: ExclusionZones | None) -> object:
    """``representation`` sans ce que couvrent ``zones`` quand c'est une mise en
    page ; inchangée sinon (un texte ne se situe pas sur la page)."""
    if zones is None or not isinstance(representation, CanonicalLayout):
        return representation
    return apply_exclusions(representation, zones)


__all__ = ["apply_exclusions", "without_zones", "zones_of"]
