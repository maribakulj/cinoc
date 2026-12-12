"""La page « Erreurs » d'un rapport servi (couche 8) : l'index des erreurs, lu
et filtré **côté serveur**, sans script.

Transport mince de ``cinoc.app.error_index`` — la capacité de ``cinoc errors
search``, de ``GET /api/reports/{name}/errors`` et des outils MCP ``errors_*``
(D-406). Ce module ne fait qu'assembler le contexte du gabarit : les filtres du
formulaire (une requête ``GET``, donc une URL qu'on partage), une page de
résultats ou de groupes, et les liens qui changent un filtre à la fois.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlencode

from cinoc.adapters.storage.error_index_store import GroupBy
from cinoc.app.document_errors import units_on_image
from cinoc.app.error_index import (
    ErrorIndexError,
    OccurrenceQuery,
    OccurrenceRow,
    describe_index,
    group_occurrences,
    index_path_for,
    search_occurrences,
)
from cinoc.app.error_types import load_error_types
from cinoc.evaluation.occurrences import OccurrenceKind
from cinoc.interfaces.web.i18n import strings_for

#: Lignes par page : assez pour lire, peu pour charger vite.
PAGE_SIZE = 100

_KINDS: tuple[OccurrenceKind, ...] = ("substitution", "deletion", "insertion", "mixed")
_GROUPS: tuple[GroupBy, ...] = ("confusion", "kind", "type", "document", "pipeline")


@dataclass(frozen=True)
class ErrorFilters:
    """Les filtres reçus de la page (champs vides = pas de filtre)."""

    view: str | None = None
    pipeline: str | None = None
    document: str | None = None
    kind: str | None = None
    error_type: str | None = None
    reference: str | None = None
    hypothesis: str | None = None
    contains: str | None = None
    tolerated: bool = False
    group_by: str | None = None
    offset: int = 0

    def params(self, lang: str, **changes: object) -> dict[str, str]:
        """Les paramètres d'URL de ces filtres, ``changes`` appliqués ; les
        valeurs vides sont omises."""
        values: dict[str, object] = {**self.__dict__, "lang": lang, **changes}
        return {
            key: ("1" if value is True else str(value))
            for key, value in values.items()
            if value not in (None, "", False, 0)
        }


def errors_page_context(
    name: str, origin: Path, filters: ErrorFilters, lang: str
) -> dict[str, object]:
    """Le contexte de ``errors.html`` pour le rapport ``name`` dont le
    ``RunResult`` d'origine est ``origin``."""
    t = strings_for(lang)
    base = f"/reports/{quote(name, safe='')}"
    context: dict[str, object] = {
        "report_name": name,
        "report_href": f"{base}?lang={lang}",
        "base": base,
        "filters": filters,
        "kinds": {kind: t[f"errors_kind_{kind}"] for kind in _KINDS},
        "types": (types := load_error_types().labels(lang)),
        "groups": {group: t[f"errors_by_{group}"] for group in _GROUPS},
        "missing": False,
        "problem": None,
        "build_command": f"cinoc errors build {origin.name} "
        "--spec <config.yaml> --resume-dir <cache>",
    }
    if not index_path_for(origin).is_file():
        context["missing"] = True
        return context
    try:
        context["index"] = description = describe_index(origin)
        query = OccurrenceQuery(
            view=filters.view or None,
            pipelines=(filters.pipeline,) if filters.pipeline else (),
            documents=(filters.document,) if filters.document else (),
            kinds=(filters.kind,) if filters.kind in _KINDS else (),  # type: ignore[arg-type]
            error_types=(filters.error_type,) if filters.error_type in types else (),
            reference=filters.reference,
            hypothesis=filters.hypothesis,
            contains=filters.contains or None,
            tolerated=filters.tolerated,
            limit=PAGE_SIZE,
            offset=max(filters.offset, 0),
        )
        if filters.group_by in _GROUPS:
            groups = group_occurrences(origin, query, filters.group_by)  # type: ignore[arg-type]
            context["groups_page"] = groups
            total, shown, following = (
                groups.total_groups,
                len(groups.rows),
                groups.next_offset,
            )
            context["group_links"] = [
                f"{base}/errors?{urlencode(_drill(filters, lang, row.key))}"
                for row in groups.rows
            ]
        else:
            page = search_occurrences(origin, query)
            context["page"] = page
            total, shown, following = page.total, len(page.rows), page.next_offset
            drawn = units_on_image(origin)
            context["row_links"] = [
                document_href(base, row.document, row.view, lang, anchor(row))
                for row in page.rows
            ]
            context["line_images"] = [
                f"{base}/line/{quote(row.document, safe='')}?"
                + urlencode(
                    {"view": row.view, "pipeline": row.pipeline, "line": row.line}
                )
                if row.line is not None
                and (row.view, row.pipeline, row.document) in drawn
                else None
                for row in page.rows
            ]
    except ErrorIndexError as exc:
        context["problem"] = str(exc)
        return context
    offset = max(filters.offset, 0)
    context["range"] = (offset + 1 if shown else 0, offset + shown, total)

    def link(**changes: object) -> str:
        return f"{base}/errors?{urlencode(filters.params(lang, **changes))}"

    context["prev_href"] = link(offset=max(offset - PAGE_SIZE, 0)) if offset else None
    context["next_href"] = None if following is None else link(offset=following)
    context["views"] = description.views
    context["pipelines"] = description.pipelines
    return context


def document_href(base: str, document: str, view: str, lang: str, at: str) -> str:
    """Le lien vers la page d'un document sous une vue, à l'ancre ``at``."""
    query = urlencode({"view": view, "lang": lang})
    return f"{base}/document/{quote(document, safe='')}?{query}#{at}"


def anchor(row: OccurrenceRow) -> str:
    """L'ancre d'une occurrence dans la page de son document."""
    return occurrence_anchor(row.pipeline, row.rank, tolerated=row.rule is not None)


def occurrence_anchor(pipeline: str, rank: int, *, tolerated: bool = False) -> str:
    """L'ancre d'une occurrence : son pipeline (encodé : un identifiant HTML
    sûr et injectif) et son rang, comptée (``o``) ou tolérée (``t``)."""
    return f"{'t' if tolerated else 'o'}-{pipeline.encode('utf-8').hex()}-{rank}"


def _drill(filters: ErrorFilters, lang: str, key: dict[str, str]) -> dict[str, str]:
    """Les filtres qui ouvrent les occurrences d'un groupe."""
    return filters.params(lang, group_by=None, offset=0, **key)


__all__ = [
    "PAGE_SIZE",
    "ErrorFilters",
    "anchor",
    "occurrence_anchor",
    "document_href",
    "errors_page_context",
]
