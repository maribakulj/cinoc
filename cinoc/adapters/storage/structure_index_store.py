"""Les tables de structure de l'index des erreurs (couche 5, D-427) : zones et
événements de lignes, écrites avec le reste de l'index, lues par filtres typés.

Comme pour les occurrences, **aucun SQL ne vient de l'appelant** : une recherche
est un ``StructureFilter`` ; le store en fait une requête paramétrée, sur une
connexion en lecture seule (``ErrorIndexStore.connect``).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import astuple, dataclass, fields
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:  # pragma: no cover
    from cinoc.adapters.storage.error_index_store import ErrorIndexStore

STRUCTURE_SCHEMA = """
CREATE TABLE zones (
    view TEXT NOT NULL, pipeline TEXT NOT NULL, document TEXT NOT NULL,
    page INTEGER NOT NULL, side TEXT NOT NULL, zone INTEGER NOT NULL,
    x0 INTEGER NOT NULL, y0 INTEGER NOT NULL, x1 INTEGER NOT NULL, y1 INTEGER NOT NULL,
    page_width INTEGER NOT NULL, page_height INTEGER NOT NULL,
    status TEXT NOT NULL, pair INTEGER, truth_category TEXT, output_category TEXT,
    reading INTEGER, "group" TEXT NOT NULL,
    PRIMARY KEY (view, pipeline, document, page, side, zone)
);
CREATE INDEX zones_status ON zones (view, side, status);
CREATE TABLE line_events (
    view TEXT NOT NULL, pipeline TEXT NOT NULL, document TEXT NOT NULL,
    page INTEGER NOT NULL, side TEXT NOT NULL, line INTEGER NOT NULL,
    event TEXT NOT NULL, region TEXT, chars INTEGER NOT NULL,
    x0 INTEGER NOT NULL, y0 INTEGER NOT NULL, x1 INTEGER NOT NULL, y1 INTEGER NOT NULL,
    page_width INTEGER NOT NULL, page_height INTEGER NOT NULL,
    PRIMARY KEY (view, pipeline, document, page, side, line, event)
);
CREATE INDEX line_events_event ON line_events (view, event);
"""

Side = Literal["truth", "output"]


@dataclass(frozen=True)
class ZoneRecord:
    """Une zone localisée d'une page, côté VT ou sortie, vue par ce pipeline.

    ``zone`` et ``pair`` comptent à partir de 1 dans l'ordre déclaré de leur côté ;
    ``reading`` est le rang dans l'ordre de lecture, ``group`` le chemin du groupe
    logique qui la porte (``"2.1"`` ; vide à la racine)."""

    view: str
    pipeline: str
    document: str
    page: int
    side: Side
    zone: int
    x0: int
    y0: int
    x1: int
    y1: int
    page_width: int
    page_height: int
    status: str
    pair: int | None
    truth_category: str | None
    output_category: str | None
    reading: int | None
    group: str


@dataclass(frozen=True)
class LineEventRecord:
    """Un événement d'une ligne (``line`` à partir de 1, parmi les lignes
    localisées de son côté sur la page)."""

    view: str
    pipeline: str
    document: str
    page: int
    side: Side
    line: int
    event: str
    #: La région de la VT qui porte la ligne ; ``None`` côté sortie.
    region: str | None
    chars: int
    x0: int
    y0: int
    x1: int
    y1: int
    page_width: int
    page_height: int


_ZONE_COLUMNS = tuple(f'"{f.name}"' for f in fields(ZoneRecord))
_EVENT_COLUMNS = tuple(f.name for f in fields(LineEventRecord))

#: Les regroupements offerts, et les colonnes qui font la clé de chacun ; le côté
#: est dans chaque clé de zone (un statut, une paire, s'y lisent d'un côté).
ZoneGroupBy = Literal["status", "types", "document", "pipeline"]
EventGroupBy = Literal["event", "document", "pipeline"]
_ZONE_GROUPS: dict[str, tuple[str, ...]] = {
    "status": ("side", "status"),
    "types": ("side", "truth_category", "output_category"),
    "document": ("side", "document"),
    "pipeline": ("side", "pipeline"),
}
_EVENT_GROUPS: dict[str, tuple[str, ...]] = {
    "event": ("side", "event"),
    "document": ("document",),
    "pipeline": ("pipeline",),
}


@dataclass(frozen=True)
class StructureFilter:
    """Une sélection de zones ou d'événements ; un champ vide ne filtre pas.
    ``statuses`` vaut pour les zones, ``events`` pour les lignes."""

    view: str | None = None
    pipelines: tuple[str, ...] = ()
    documents: tuple[str, ...] = ()
    side: Literal["truth", "output"] | None = None
    statuses: tuple[str, ...] = ()
    events: tuple[str, ...] = ()
    truth_categories: tuple[str, ...] = ()
    output_categories: tuple[str, ...] = ()


@dataclass(frozen=True)
class StructureGroup:
    """Un groupe : sa clé (colonnes du regroupement) et son effectif."""

    key: tuple[str | None, ...]
    count: int


def write_structure(
    connection: sqlite3.Connection,
    zones: Iterable[ZoneRecord],
    events: Iterable[LineEventRecord],
) -> None:
    """Remplit les deux tables, dans la connexion d'écriture de l'index."""
    connection.executemany(
        f"INSERT INTO zones VALUES ({', '.join('?' * len(_ZONE_COLUMNS))})",
        (astuple(z) for z in zones),
    )
    connection.executemany(
        f"INSERT INTO line_events VALUES ({', '.join('?' * len(_EVENT_COLUMNS))})",
        (astuple(e) for e in events),
    )


class StructureIndex:
    """Les tables de structure d'un index, en lecture."""

    def __init__(self, store: ErrorIndexStore) -> None:
        self._store = store

    def zones(
        self, selection: StructureFilter, *, limit: int, offset: int = 0
    ) -> tuple[int, tuple[ZoneRecord, ...]]:
        """``(total, page)`` des zones, dans l'ordre des pages."""
        total, rows = self._rows(
            "zones", _ZONE_COLUMNS, selection, limit, offset,
            "view, pipeline, document, page, side, zone",
        )  # fmt: skip
        return total, tuple(ZoneRecord(*row) for row in rows)

    def line_events(
        self, selection: StructureFilter, *, limit: int, offset: int = 0
    ) -> tuple[int, tuple[LineEventRecord, ...]]:
        """``(total, page)`` des événements de lignes, dans l'ordre des pages."""
        total, rows = self._rows(
            "line_events", _EVENT_COLUMNS, selection, limit, offset,
            "view, pipeline, document, page, side, line, event",
        )  # fmt: skip
        return total, tuple(LineEventRecord(*row) for row in rows)

    def group_zones(
        self,
        selection: StructureFilter,
        by: ZoneGroupBy,
        *,
        limit: int,
        offset: int = 0,
    ) -> tuple[int, tuple[StructureGroup, ...]]:
        return self._group("zones", _ZONE_GROUPS[by], selection, limit, offset)

    def group_line_events(
        self,
        selection: StructureFilter,
        by: EventGroupBy,
        *,
        limit: int,
        offset: int = 0,
    ) -> tuple[int, tuple[StructureGroup, ...]]:
        return self._group("line_events", _EVENT_GROUPS[by], selection, limit, offset)

    def _rows(
        self,
        table: Literal["zones", "line_events"],
        columns: tuple[str, ...],
        selection: StructureFilter,
        limit: int,
        offset: int,
        ordering: str,
    ) -> tuple[int, list[Any]]:
        where, params = _where(selection, table)
        with closing(self._store.connect()) as connection:
            (total,) = connection.execute(
                f"SELECT COUNT(*) FROM {table} {where}", params
            ).fetchone()
            rows = connection.execute(
                f"SELECT {', '.join(columns)} FROM {table} {where} "
                f"ORDER BY {ordering} LIMIT ? OFFSET ?",
                (*params, limit, offset),
            ).fetchall()
        return int(total), rows

    def _group(
        self,
        table: Literal["zones", "line_events"],
        key: tuple[str, ...],
        selection: StructureFilter,
        limit: int,
        offset: int,
    ) -> tuple[int, tuple[StructureGroup, ...]]:
        """Les groupes les plus nombreux d'abord, puis par clé (ordre total ; une
        clé absente, ``NULL``, se range en premier)."""
        columns = ", ".join(key)
        where, params = _where(selection, table)
        with closing(self._store.connect()) as connection:
            (total,) = connection.execute(
                f"SELECT COUNT(*) FROM (SELECT 1 FROM {table} {where} "
                f"GROUP BY {columns})",
                params,
            ).fetchone()
            rows = connection.execute(
                f"SELECT {columns}, COUNT(*) FROM {table} {where} "
                f"GROUP BY {columns} ORDER BY COUNT(*) DESC, {columns} "
                "LIMIT ? OFFSET ?",
                (*params, limit, offset),
            ).fetchall()
        width = len(key)
        return int(total), tuple(
            StructureGroup(tuple(row[:width]), int(row[width])) for row in rows
        )


def _where(
    selection: StructureFilter, table: Literal["zones", "line_events"]
) -> tuple[str, tuple[object, ...]]:
    """La clause ``WHERE``, **paramétrée** ; les filtres propres à l'autre table
    ne s'appliquent pas."""
    clauses: list[str] = []
    params: list[object] = []
    for column, value in (("view", selection.view), ("side", selection.side)):
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    pairs: list[tuple[str, tuple[str, ...]]] = [
        ("pipeline", selection.pipelines),
        ("document", selection.documents),
    ]
    if table == "zones":
        pairs += [
            ("status", selection.statuses),
            ("truth_category", selection.truth_categories),
            ("output_category", selection.output_categories),
        ]
    else:
        pairs.append(("event", selection.events))
    for column, values in pairs:
        if values:
            clauses.append(f"{column} IN ({', '.join('?' * len(values))})")
            params.extend(values)
    return (f"WHERE {' AND '.join(clauses)}" if clauses else ""), tuple(params)


__all__ = [
    "STRUCTURE_SCHEMA",
    "EventGroupBy",
    "LineEventRecord",
    "Side",
    "StructureFilter",
    "StructureGroup",
    "StructureIndex",
    "ZoneGroupBy",
    "ZoneRecord",
    "write_structure",
]
