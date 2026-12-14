"""La page à calques (couche 6, I6, D-429) : les zones que l'index de structure a
rangées, dessinées sur l'image de la page.

Une **couche** est la vérité terrain (``truth``) ou la sortie d'un pipeline ; une
**lecture** choisit ce que dit la couleur : le **statut** de chaque zone (celui que
le rapport dessine), sa **catégorie** commune, ou l'**ordre** de lecture (chaque
zone numérotée, une couleur par couche). Les statuts de la VT dépendent du pipeline
qui la regarde : celui de la première couche de sortie demandée, sinon le premier
de l'index ; le plan le nomme (``truth_seen_by``).

Le plan (:func:`layer_plan`) ne lit que l'index : boîtes en fractions de la page,
couleurs, légende — ce qui est dessiné, compté, et rien d'autre. Le rendu
(:func:`layered_page`) le pose sur l'image (``adapters.images``). Une zone d'une
page sans dimensions déclarées ne se place pas : elle est comptée à part
(``unplaced``), jamais devinée.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cinoc.adapters.images import DrawnBox, draw_boxes
from cinoc.adapters.storage.structure_index_store import (
    StructureFilter,
    StructureIndex,
    ZoneRecord,
)
from cinoc.app.error_index import ErrorIndexError, open_index
from cinoc.evaluation.region_types import CATEGORIES

Reading = Literal["status", "category", "order"]
TRUTH = "truth"

#: Couleur de chaque statut, de chaque catégorie, de chaque couche (ordre).
STATUS_COLORS = {
    "matched": "#2e7d32",
    "merge": "#c62828",
    "split": "#ef6c00",
    "merge_allowable": "#1565c0",
    "split_allowable": "#00838f",
    "imprecise": "#f9a825",
    "spurious": "#6a1b9a",
    "missed": "#ad1457",
}
LAYER_PALETTE = (
    "#1565c0", "#c62828", "#2e7d32", "#6a1b9a", "#ef6c00", "#00838f", "#ad1457",
    "#f9a825", "#4e342e", "#37474f", "#558b2f", "#283593", "#d84315", "#00695c",
    "#757575",
)  # fmt: skip
CATEGORY_COLORS = dict(zip(CATEGORIES, LAYER_PALETTE, strict=True))
_TRUTH_COLOR = "#212121"
#: Zones lues au plus pour une page (une page n'en porte jamais autant).
_MAX_ZONES = 100_000


class LayerQuery(BaseModel):
    """Les couches à dessiner, la lecture, la vue (la première vue de structure de
    l'index si ``None``) et la page (à partir de 1)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    layers: tuple[str, ...] = Field(min_length=1)
    reading: Reading = "status"
    view: str | None = None
    page: int = Field(default=1, ge=1)


class PlannedBox(BaseModel):
    """Une zone à dessiner : sa couche, son numéro, sa clé de légende."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    layer: str
    zone: int
    key: str
    color: str
    label: str | None
    box: tuple[float, float, float, float]


class LegendEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    layer: str
    key: str
    color: str
    count: int


class LayerPlan(BaseModel):
    """Ce qui se dessine sur une page, et sa légende."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    document: str
    view: str
    page: int
    reading: Reading
    layers: tuple[str, ...]
    #: Les pipelines dont l'index range les zones de ce document : les couches
    #: possibles, avec ``truth``.
    available: tuple[str, ...]
    truth_seen_by: str | None
    boxes: tuple[PlannedBox, ...]
    legend: tuple[LegendEntry, ...]
    unplaced: int


class LayeredPage(BaseModel):
    """L'image dessinée (JPEG) et ce que dit le plan, sans ses boîtes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    plan: LayerPlan
    jpeg: bytes

    @property
    def legend(self) -> tuple[LegendEntry, ...]:
        return self.plan.legend


def layer_plan(result_path: Path, document: str, query: LayerQuery) -> LayerPlan:
    """Le plan des couches de ``document`` (voir le module) ; vue, document ou
    couche inconnus sont refusés en les nommant."""
    store, meta = open_index(result_path, None, ())
    views = json.loads(meta["structure_views"])
    view = query.view if query.view is not None else (views[0] if views else None)
    if view is None or view not in views:
        raise ErrorIndexError(
            f"vue {query.view!r} : aucune structure rangée (vues : {views})."
        )
    _, rows = StructureIndex(store).zones(
        StructureFilter(view=view, documents=(document,)), limit=_MAX_ZONES
    )
    if not rows:
        raise ErrorIndexError(f"document {document!r} : aucune zone rangée ({view}).")
    pipelines = sorted({r.pipeline for r in rows})
    if unknown := [n for n in query.layers if n != TRUTH and n not in pipelines]:
        raise ErrorIndexError(
            f"couche(s) {unknown} inconnue(s) (connues : {[TRUTH, *pipelines]})."
        )
    outputs = [n for n in query.layers if n != TRUTH]
    seer = outputs[0] if outputs else pipelines[0]
    rows = tuple(r for r in rows if r.page == query.page)
    boxes: list[PlannedBox] = []
    unplaced = 0
    layer_colors = dict(zip(query.layers, LAYER_PALETTE, strict=False))
    layer_colors[TRUTH] = _TRUTH_COLOR
    for layer in query.layers:
        chosen = (
            [r for r in rows if r.side == "truth" and r.pipeline == seer]
            if layer == TRUTH
            else [r for r in rows if r.side == "output" and r.pipeline == layer]
        )
        for row in chosen:
            if not row.page_width or not row.page_height:
                unplaced += 1
                continue
            key, color = _reading(row, query.reading, layer_colors[layer], layer)
            boxes.append(
                PlannedBox(
                    layer=layer,
                    zone=row.zone,
                    key=key,
                    color=color,
                    label=(
                        None
                        if query.reading != "order" or row.reading is None
                        else str(row.reading)
                    ),
                    box=(
                        row.x0 / row.page_width,
                        row.y0 / row.page_height,
                        row.x1 / row.page_width,
                        row.y1 / row.page_height,
                    ),
                )
            )
    return LayerPlan(
        run_id=meta["run_id"],
        document=document,
        view=view,
        page=query.page,
        reading=query.reading,
        layers=query.layers,
        available=tuple(pipelines),
        truth_seen_by=seer if TRUTH in query.layers else None,
        boxes=tuple(boxes),
        legend=legend_of(boxes),
        unplaced=unplaced,
    )


def layered_page(
    result_path: Path,
    document: str,
    image: str | Path,
    query: LayerQuery,
    *,
    max_px: int,
) -> LayeredPage | None:
    """L'image ``image`` de la page, réduite, les couches du plan dessinées dessus ;
    ``None`` si l'image est illisible ou si Pillow manque (extra ``[images]``)."""
    plan = layer_plan(result_path, document, query)
    raw = draw_boxes(
        image,
        [
            DrawnBox(
                box=b.box,
                color=b.color,
                fill=b.layer != TRUTH,
                width=3 if b.layer == TRUTH else 2,
                label=b.label,
            )
            for b in plan.boxes
        ],
        max_px=max_px,
    )
    return None if raw is None else LayeredPage(plan=plan, jpeg=raw)


def _reading(
    row: ZoneRecord, reading: Reading, layer_color: str, layer: str
) -> tuple[str, str]:
    """La clé de légende d'une zone et sa couleur."""
    if reading == "status":
        return row.status, STATUS_COLORS.get(row.status, _TRUTH_COLOR)
    if reading == "category":
        own = row.truth_category if row.side == "truth" else row.output_category
        category = own or "untyped"
        return category, CATEGORY_COLORS.get(category, _TRUTH_COLOR)
    return layer, layer_color


def legend_of(boxes: list[PlannedBox]) -> tuple[LegendEntry, ...]:
    """Une entrée par (couche, clé, couleur), avec le nombre de zones dessinées."""
    counts: dict[tuple[str, str, str], int] = {}
    for b in boxes:
        counts[(b.layer, b.key, b.color)] = counts.get((b.layer, b.key, b.color), 0) + 1
    return tuple(
        LegendEntry(layer=layer, key=key, color=color, count=n)
        for (layer, key, color), n in counts.items()
    )


__all__ = [
    "CATEGORY_COLORS",
    "LAYER_PALETTE",
    "STATUS_COLORS",
    "LayerPlan",
    "LayerQuery",
    "LayeredPage",
    "LegendEntry",
    "PlannedBox",
    "Reading",
    "layer_plan",
    "layered_page",
    "legend_of",
]
