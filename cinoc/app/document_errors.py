"""Un document vu par l'index des erreurs (couche 6) : ses textes comparés, ses
occurrences à leur place, et ses lignes sur l'image.

La page « Document » du web (D-409) et l'outil MCP ``line_image`` lisent ici ce
que l'index a rangé ; rien n'est recalculé. Les positions d'une occurrence sont
des rangs dans les textes que la vue a comparés (table ``texts``) ; sa ligne
est une ligne de la VT, et sa boîte n'existe que si l'index a vérifié que cette
ligne est celle de l'ALTO (``lines_on_image``, D-409) — sinon pas de boîte,
jamais une boîte approchée.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from cinoc.adapters.storage.error_index_store import ErrorIndexStore, OccurrenceFilter
from cinoc.app.error_index import ErrorIndexError, OccurrenceRow, open_index

#: Occurrences rendues au plus par unité : une sortie vide sur une page longue
#: en compte des milliers ; au-delà, la page le dit (``truncated``).
MAX_UNIT_OCCURRENCES = 2000


class LineBox(BaseModel):
    """Une ligne de VT sur la page, en **fractions** de la page (0 → 1) : la
    même boîte vaut sur l'image entière et sur toute réduction de l'image."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    line: int
    left: float
    top: float
    width: float
    height: float


class UnitErrors(BaseModel):
    """Une unité (pipeline × document, sous une vue) : ses deux textes et ses
    occurrences, comptées puis tolérées."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str
    reference: str
    hypothesis: str
    substitutions: int
    deletions: int
    insertions: int
    reference_length: int
    lines_on_image: bool
    occurrences: tuple[OccurrenceRow, ...]
    tolerated: tuple[OccurrenceRow, ...]
    truncated: bool


class DocumentErrors(BaseModel):
    """Ce que l'index sait d'un document sous une vue."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    document: str
    view: str
    #: La métrique dont les occurrences de cette vue sont les éditions.
    metric: str
    views: tuple[str, ...]
    lines: tuple[LineBox, ...]
    units: tuple[UnitErrors, ...]


def document_errors(
    result_path: Path, document: str, view: str | None = None
) -> DocumentErrors:
    """Les unités de ``document`` sous ``view`` (la première vue indexée du
    document si ``None``). Un document ou une vue inconnus sont refusés en les
    nommant."""
    store, meta = open_index(result_path, view, ())
    units = [u for u in store.units() if u.document == document]
    if not units:
        raise ErrorIndexError(f"document {document!r} absent de l'index.")
    views = tuple(sorted({u.view for u in units}))
    chosen = view if view is not None else views[0]
    if chosen not in views:
        raise ErrorIndexError(
            f"le document {document!r} n'est pas noté sous la vue {chosen!r} "
            f"(notées : {list(views)})."
        )
    shown = [u for u in units if u.view == chosen]
    metric: str = json.loads(meta["metrics"])[chosen]
    rows: list[UnitErrors] = []
    for unit in shown:
        compared = store.text(unit.view, unit.pipeline, unit.document)
        if compared is None:
            raise ErrorIndexError("index sans textes comparés : reconstruisez-le.")
        selection = OccurrenceFilter(
            view=chosen, pipelines=(unit.pipeline,), documents=(document,)
        )
        found: dict[str, tuple[OccurrenceRow, ...]] = {}
        total = 0
        for table in ("occurrences", "tolerated"):
            count, records = store.search(
                selection, limit=MAX_UNIT_OCCURRENCES, table=table
            )
            total = max(total, count)
            found[table] = tuple(
                OccurrenceRow(metric=metric, **r.__dict__) for r in records
            )
        rows.append(
            UnitErrors(
                pipeline=unit.pipeline,
                reference=compared.reference,
                hypothesis=compared.hypothesis,
                substitutions=unit.substitutions,
                deletions=unit.deletions,
                insertions=unit.insertions,
                reference_length=unit.reference_length,
                lines_on_image=unit.lines_on_image,
                occurrences=found["occurrences"],
                tolerated=found["tolerated"],
                truncated=total > MAX_UNIT_OCCURRENCES,
            )
        )
    drawn = any(u.lines_on_image for u in shown)
    return DocumentErrors(
        run_id=meta["run_id"],
        document=document,
        view=chosen,
        metric=metric,
        views=views,
        lines=_line_boxes(store, document) if drawn else (),
        units=tuple(rows),
    )


def line_box(
    result_path: Path, view: str, pipeline: str, document: str, line: int
) -> LineBox:
    """La boîte de la ligne ``line`` d'une occurrence de l'unité (``view``,
    ``pipeline``, ``document``) : refusée si l'index n'a pas vérifié que les
    lignes de **cette** unité sont celles de l'ALTO."""
    store, _ = open_index(result_path, view, (pipeline,))
    if (view, pipeline, document) not in _on_image(store):
        raise ErrorIndexError(
            f"les lignes de {document!r} sous {view!r} / {pipeline!r} ne sont pas "
            "vérifiées sur l'image."
        )
    boxes = {box.line: box for box in _line_boxes(store, document)}
    if line not in boxes:
        raise ErrorIndexError(f"ligne {line} absente de la VT de {document!r}.")
    return boxes[line]


def units_on_image(result_path: Path) -> frozenset[tuple[str, str, str]]:
    """Les unités (vue, pipeline, document) dont les lignes se dessinent."""
    store, _ = open_index(result_path, None, ())
    return _on_image(store)


def _on_image(store: ErrorIndexStore) -> frozenset[tuple[str, str, str]]:
    return frozenset(
        (u.view, u.pipeline, u.document) for u in store.units() if u.lines_on_image
    )


def _line_boxes(store: ErrorIndexStore, document: str) -> tuple[LineBox, ...]:
    found = store.page(document)
    if found is None:
        return ()
    page, lines = found
    return tuple(
        LineBox(
            line=r.line,
            left=r.x0 / page.width,
            top=r.y0 / page.height,
            width=(r.x1 - r.x0) / page.width,
            height=(r.y1 - r.y0) / page.height,
        )
        for r in lines
    )


__all__ = [
    "MAX_UNIT_OCCURRENCES",
    "DocumentErrors",
    "LineBox",
    "UnitErrors",
    "document_errors",
    "line_box",
    "units_on_image",
]
