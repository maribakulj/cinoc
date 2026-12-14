"""La page d'une inspection, ses découpages dessinés sur l'image (couche 6, I7,
D-430) : ce qu'un agent regarde par MCP (``inspection_image``), comme une personne
regarde la page servie ``GET /inspections/{name}``.

Les mêmes dessins que la page à calques d'un run (``app.layered_page``), **sans
statut** : une inspection n'a pas de vérité terrain, rien n'y est apparié, aucune
zone n'est « juste » ou « en trop ». La couleur dit la **catégorie** commune de la
zone, ou sa couche quand la lecture est l'**ordre** (chaque zone numérotée dans
l'ordre de lecture déclaré). Ce que la page ne montre pas — un découpage absent,
illisible, des zones sans position — est rendu avec le plan (``notes``), comme dans
le fichier de l'inspection : ce qui manque à l'écran ne doit pas passer pour ce
que le segmenteur n'a pas trouvé.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from cinoc.adapters.images import DrawnBox, draw_boxes
from cinoc.app.inspection import Inspection, InspectionError, InspectionNote
from cinoc.app.layered_page import (
    CATEGORY_COLORS,
    LAYER_PALETTE,
    LegendEntry,
    PlannedBox,
    legend_of,
)
from cinoc.evaluation.qc_payloads import LayoutLayerView, OutlineGroup

InspectionReading = Literal["category", "order"]
#: Couleur d'une zone de catégorie inconnue du vocabulaire commun.
_OTHER = "#212121"


class InspectionQuery(BaseModel):
    """Les découpages à dessiner (``None`` : tous ceux de la page ; vide : la page
    seule) et la lecture."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    layers: tuple[str, ...] | None = None
    reading: InspectionReading = "category"


class InspectionPlan(BaseModel):
    """Ce qui se dessine sur une page d'inspection, sa légende, et ce qu'elle ne
    montre pas."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str
    document: str
    reading: InspectionReading
    layers: tuple[str, ...]
    #: Les découpages lus pour cette page : les couches possibles.
    available: tuple[str, ...]
    boxes: tuple[PlannedBox, ...]
    legend: tuple[LegendEntry, ...]
    notes: tuple[InspectionNote, ...]


class InspectedPage(BaseModel):
    """L'image dessinée (JPEG) et son plan."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    plan: InspectionPlan
    jpeg: bytes


class InspectionSummary(BaseModel):
    """Une inspection telle qu'un agent la choisit : ses pages, ses découpages, ce
    qu'elle ne montre pas."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    title: str
    views: tuple[str, ...]
    documents: tuple[str, ...]
    notes: tuple[InspectionNote, ...]


def inspection_summary(name: str, inspection: Inspection) -> InspectionSummary:
    """Le résumé de ``inspection``, enregistrée sous ``name``."""
    return InspectionSummary(
        name=name,
        title=inspection.title,
        views=inspection.views,
        documents=tuple(page.document_id for page in inspection.pages),
        notes=inspection.notes,
    )


def inspection_plan(
    inspection: Inspection, document: str, query: InspectionQuery
) -> InspectionPlan:
    """Le plan de ``document`` (voir le module) ; document ou découpage inconnus
    sont refusés en les nommant."""
    page = next((p for p in inspection.pages if p.document_id == document), None)
    if page is None:
        known = [p.document_id for p in inspection.pages]
        raise InspectionError(f"document {document!r} absent de l'inspection {known}.")
    by_name = {layer.name: layer for layer in page.layers}
    names = tuple(by_name) if query.layers is None else query.layers
    if unknown := [n for n in names if n not in by_name]:
        raise InspectionError(
            f"découpage(s) {unknown} non lu(s) pour {document!r} "
            f"(lus : {list(by_name)})."
        )
    colors = dict(zip(names, LAYER_PALETTE, strict=False))
    boxes = [
        box
        for name in names
        for box in _boxes(by_name[name], query.reading, colors[name])
    ]
    return InspectionPlan(
        title=inspection.title,
        document=document,
        reading=query.reading,
        layers=names,
        available=tuple(by_name),
        boxes=tuple(boxes),
        legend=legend_of(boxes),
        notes=tuple(n for n in inspection.notes if n.document == document),
    )


def inspection_page(
    inspection: Inspection,
    document: str,
    query: InspectionQuery,
    *,
    max_px: int,
) -> InspectedPage | None:
    """L'image de la page, réduite, ses découpages dessinés dessus ; ``None`` si
    l'image est illisible ou si Pillow manque (extra ``[images]``)."""
    plan = inspection_plan(inspection, document, query)
    source = inspection.images.get(document)
    raw = (
        None
        if source is None
        else draw_boxes(
            source,
            [
                DrawnBox(box=b.box, color=b.color, fill=True, width=2, label=b.label)
                for b in plan.boxes
            ],
            max_px=max_px,
        )
    )
    return None if raw is None else InspectedPage(plan=plan, jpeg=raw)


def _boxes(
    layer: LayoutLayerView, reading: InspectionReading, color: str
) -> list[PlannedBox]:
    """Les zones d'un découpage, en fractions de la page (repère 1000 × ``height``)."""
    rank = {zone: k + 1 for k, zone in enumerate(_flatten(layer.outline))}
    planned = []
    for zone, (x0, y0, x1, y1) in enumerate(layer.boxes):
        category = layer.categories[zone] if layer.categories else "untyped"
        key, tint = (
            (category, CATEGORY_COLORS.get(category, _OTHER))
            if reading == "category"
            else (layer.name, color)
        )
        planned.append(
            PlannedBox(
                layer=layer.name,
                zone=zone,
                key=key,
                color=tint,
                label=str(rank[zone]) if reading == "order" and zone in rank else None,
                box=(x0 / 1000, y0 / layer.height, x1 / 1000, y1 / layer.height),
            )
        )
    return planned


def _flatten(outline: tuple[int | OutlineGroup, ...]) -> list[int]:
    """Les indices de l'ordre de lecture, groupes dépliés dans leur ordre."""
    flat: list[int] = []
    for item in outline:
        flat.extend([item] if isinstance(item, int) else _flatten(item.members))
    return flat


__all__ = [
    "InspectedPage",
    "InspectionPlan",
    "InspectionQuery",
    "InspectionReading",
    "InspectionSummary",
    "inspection_page",
    "inspection_plan",
    "inspection_summary",
]
