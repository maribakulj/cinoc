"""Chercher et grouper la structure d'un run dans son index (couche 6, I4, D-427).

Les zones et les événements de lignes rangés par ``build_error_index``
(``app.structure_index``), filtrés par vue, pipeline, document, côté, statut,
événement, catégorie de la VT ou de la sortie ; chaque ligne garde son run, sa vue,
son pipeline, son document et sa page. Aucune lecture neuve : l'index retombe sur les
statistiques publiées (H1), il ne les recalcule pas.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cinoc.adapters.storage.structure_index_store import (
    EventGroupBy,
    StructureFilter,
    StructureIndex,
    ZoneGroupBy,
)
from cinoc.app._structure_unit import LINE_EVENTS, ZONE_STATUSES
from cinoc.app.error_index import ErrorIndexError, open_index
from cinoc.app.error_search import MAX_LIMIT
from cinoc.app.structure_index import LINE_EVENT_METRICS, ZONE_METRIC
from cinoc.evaluation.region_types import CATEGORIES

StructureKind = Literal["zones", "lines"]
#: Les regroupements, par sorte : la clé d'une zone porte toujours son côté.
STRUCTURE_GROUPS: dict[str, tuple[str, ...]] = {
    "zones": ("status", "types", "document", "pipeline"),
    "lines": ("event", "document", "pipeline"),
}
#: Les statistiques publiées sur lesquelles chaque sorte retombe (H1) : la
#: provenance de ce qu'une page rend.
BASIS: dict[str, tuple[str, ...]] = {
    "zones": (ZONE_METRIC,),
    "lines": tuple(sorted(LINE_EVENT_METRICS)),
}
_KEYS = {
    "status": ("side", "status"),
    "types": ("side", "truth_category", "output_category"),
    "event": ("side", "event"),
}


class StructureQuery(BaseModel):
    """Une sélection de zones (``kind="zones"``) ou d'événements de lignes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: StructureKind = "zones"
    view: str | None = None
    pipelines: tuple[str, ...] = ()
    documents: tuple[str, ...] = ()
    side: Literal["truth", "output"] | None = None
    statuses: tuple[str, ...] = ()
    events: tuple[str, ...] = ()
    truth_categories: tuple[str, ...] = ()
    output_categories: tuple[str, ...] = ()
    limit: int = Field(default=50, ge=1, le=MAX_LIMIT)
    offset: int = Field(default=0, ge=0)


class StructurePage(BaseModel):
    """Une page de zones ou d'événements, et la suite."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    kind: StructureKind
    #: Les statistiques publiées sur lesquelles ces lignes retombent (H1).
    basis: tuple[str, ...]
    total: int
    rows: tuple[dict[str, str | int | None], ...]
    next_offset: int | None


class StructureGroupRow(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    key: dict[str, str | None]
    count: int


class StructureGroupPage(BaseModel):
    """Les groupes d'une sélection, les plus nombreux d'abord."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    kind: StructureKind
    view: str | None
    basis: tuple[str, ...]
    by: str
    total_groups: int
    rows: tuple[StructureGroupRow, ...]
    next_offset: int | None


def search_structure(result_path: Path, query: StructureQuery) -> StructurePage:
    """Les zones ou les événements de l'index de ``result_path``."""
    index, run_id = _open(result_path, query)
    selection = _selection(query)
    if query.kind == "zones":
        total, zones = index.zones(selection, limit=query.limit, offset=query.offset)
        rows = tuple(z.__dict__ for z in zones)
    else:
        total, events = index.line_events(
            selection, limit=query.limit, offset=query.offset
        )
        rows = tuple(e.__dict__ for e in events)
    following = query.offset + len(rows)
    return StructurePage(
        run_id=run_id,
        kind=query.kind,
        basis=BASIS[query.kind],
        total=total,
        rows=rows,
        next_offset=following if following < total else None,
    )


def group_structure(
    result_path: Path, query: StructureQuery, by: str
) -> StructureGroupPage:
    """La sélection groupée par ``by`` (``STRUCTURE_GROUPS`` de sa sorte)."""
    if by not in STRUCTURE_GROUPS[query.kind]:
        raise ErrorIndexError(
            f"regroupement {by!r} inconnu pour {query.kind} "
            f"(connus : {', '.join(STRUCTURE_GROUPS[query.kind])})."
        )
    index, run_id = _open(result_path, query)
    selection = _selection(query)
    if query.kind == "zones":
        zone_by: ZoneGroupBy = by  # type: ignore[assignment]
        total, groups = index.group_zones(
            selection, zone_by, limit=query.limit, offset=query.offset
        )
        names = _KEYS.get(by, ("side", by))
    else:
        event_by: EventGroupBy = by  # type: ignore[assignment]
        total, groups = index.group_line_events(
            selection, event_by, limit=query.limit, offset=query.offset
        )
        names = _KEYS.get(by, (by,))
    following = query.offset + len(groups)
    return StructureGroupPage(
        run_id=run_id,
        kind=query.kind,
        view=query.view,
        basis=BASIS[query.kind],
        by=by,
        total_groups=total,
        rows=tuple(
            StructureGroupRow(key=dict(zip(names, g.key, strict=True)), count=g.count)
            for g in groups
        ),
        next_offset=following if following < total else None,
    )


def _open(result_path: Path, query: StructureQuery) -> tuple[StructureIndex, str]:
    """L'index vérifié (``open_index``), et les noms de la requête connus :
    refusés en les nommant, jamais servis comme une liste vide."""
    store, meta = open_index(result_path, None, query.pipelines)
    views = json.loads(meta["structure_views"])
    if query.view is not None and query.view not in views:
        raise ErrorIndexError(
            f"vue {query.view!r} : aucune structure rangée (vues : {views})."
        )
    for name, values, known in (
        ("statut", query.statuses, ZONE_STATUSES.values()),
        ("événement", query.events, LINE_EVENTS),
        ("catégorie", query.truth_categories + query.output_categories, CATEGORIES),
    ):
        if unknown := sorted(set(values) - set(known)):
            raise ErrorIndexError(
                f"{name}(s) inconnu(s) : {unknown} (connus : {sorted(known)})."
            )
    return StructureIndex(store), meta["run_id"]


def _selection(query: StructureQuery) -> StructureFilter:
    return StructureFilter(
        view=query.view,
        pipelines=query.pipelines,
        documents=query.documents,
        side=query.side,
        statuses=query.statuses,
        events=query.events,
        truth_categories=query.truth_categories,
        output_categories=query.output_categories,
    )


__all__ = [
    "STRUCTURE_GROUPS",
    "StructureGroupPage",
    "StructureGroupRow",
    "StructurePage",
    "StructureKind",
    "StructureQuery",
    "group_structure",
    "search_structure",
]
