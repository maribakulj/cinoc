"""L'empreinte d'un index des erreurs (couche 6) : deux constructions des mêmes
entrées ont la même (G3), structure comprise (D-427)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import astuple

from cinoc.adapters.storage.error_index_store import (
    LineRecord,
    OccurrenceRecord,
    PageRecord,
    TextRecord,
    UnitRecord,
)
from cinoc.adapters.storage.structure_index_store import LineEventRecord, ZoneRecord


def index_fingerprint(
    metrics: dict[str, str],
    units: list[UnitRecord],
    found: list[OccurrenceRecord],
    folded: list[OccurrenceRecord],
    rest: tuple[list[TextRecord], list[PageRecord], list[LineRecord]],
    structure: tuple[tuple[ZoneRecord, ...], tuple[LineEventRecord, ...]],
) -> str:
    """SHA-256 du contenu rangé, dans un ordre total : deux constructions des
    mêmes entrées ont la même empreinte (G3)."""
    digest = hashlib.sha256(json.dumps(metrics, sort_keys=True).encode())
    texts, pages, lines = rest
    zones, events = structure
    for name, rows in (
        ("texts", [astuple(r) for r in texts]),
        ("pages", [astuple(r) for r in pages]),
        ("lines", [astuple(r) for r in lines]),
        ("zones", [_sortable(astuple(r)) for r in zones]),
        ("line_events", [_sortable(astuple(r)) for r in events]),
    ):
        digest.update(name.encode())
        for row in sorted(rows):
            digest.update(json.dumps(row).encode())
    for record in sorted(units, key=lambda u: (u.view, u.pipeline, u.document)):
        digest.update(json.dumps(record.__dict__, sort_keys=True).encode())
    for table, records in (("occurrences", found), ("tolerated", folded)):
        digest.update(table.encode())
        for occurrence in sorted(
            records, key=lambda o: (o.view, o.pipeline, o.document, o.rank)
        ):
            digest.update(json.dumps(occurrence.__dict__, sort_keys=True).encode())
    return digest.hexdigest()


def _sortable(row: tuple[object, ...]) -> tuple[object, ...]:
    """Chaque valeur précédée du nom de son type : une ligne où manque une paire
    ou une catégorie (``None``) se compare aux autres, l'ordre reste total."""
    return tuple(("", v) if v is None else (type(v).__name__, v) for v in row)


__all__ = ["index_fingerprint"]
