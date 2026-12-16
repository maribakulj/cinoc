"""Les outils MCP de la structure d'un run (couche 8, I5, D-428) : zones et
événements de lignes de l'index, cherchés ou groupés — le pendant de
``cinoc errors structure``, par les mêmes fonctions (``app.structure_search``)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from cinoc.app.error_search import MAX_LIMIT
from cinoc.app.structure_search import (
    StructureKind,
    StructureQuery,
    group_structure,
    search_structure,
)

if TYPE_CHECKING:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP

STRUCTURE_TOOLS: tuple[str, ...] = ("structure_search", "structure_group")

Side = Literal["truth", "output"]


def register_structure(server: FastMCP, indexed: Callable[[str], Path]) -> None:
    """Pose les outils de structure ; ``indexed`` résout le nom d'un run du dossier
    en son ``RunResult`` (refus d'un nom hors dossier compris)."""

    def query(**fields: Any) -> StructureQuery:
        fields["limit"] = min(max(fields.get("limit", 50), 1), MAX_LIMIT)
        fields["offset"] = max(fields.get("offset", 0), 0)
        return StructureQuery(
            **{
                k: tuple(v) if isinstance(v, list) else v
                for k, v in fields.items()
                if v is not None
            }
        )

    @server.tool()
    def structure_search(
        run: str,
        kind: StructureKind = "zones",
        view: str | None = None,
        pipelines: list[str] | None = None,
        documents: list[str] | None = None,
        side: Side | None = None,
        statuses: list[str] | None = None,
        events: list[str] | None = None,
        truth_categories: list[str] | None = None,
        output_categories: list[str] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Les zones (``kind="zones"``) de la VT et des sorties, ou les événements
        de lignes (``kind="lines"``), de toutes les pages : boîte dans le repère de
        sa page et dimensions de la page, statut (matched, merge, split,
        merge_allowable, split_allowable, imprecise, spurious, missed), paire,
        catégories VT et sortie, rang de lecture, groupe ; ou l'événement (missed,
        split, merged, crossed côté VT ; crossing, spurious côté sortie). ``basis``
        nomme les statistiques publiées sur lesquelles ces lignes retombent.
        Exige l'index du run (``cinoc errors build``)."""
        return search_structure(
            indexed(run),
            query(
                kind=kind, view=view, pipelines=pipelines, documents=documents,
                side=side, statuses=statuses, events=events,
                truth_categories=truth_categories,
                output_categories=output_categories, limit=limit, offset=offset,
            ),
        ).model_dump(mode="json")  # fmt: skip

    @server.tool()
    def structure_group(
        run: str,
        by: str = "status",
        kind: StructureKind = "zones",
        view: str | None = None,
        pipelines: list[str] | None = None,
        documents: list[str] | None = None,
        side: Side | None = None,
        statuses: list[str] | None = None,
        events: list[str] | None = None,
        truth_categories: list[str] | None = None,
        output_categories: list[str] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """La sélection groupée, les groupes les plus nombreux d'abord. Zones :
        ``status``, ``types`` (catégorie VT → catégorie sortie), ``document``,
        ``pipeline`` — le côté est dans chaque clé : une paire se lit des deux
        côtés, filtrez ``side`` pour la compter une fois. Lignes : ``event``,
        ``document``, ``pipeline``."""
        return group_structure(
            indexed(run),
            query(
                kind=kind, view=view, pipelines=pipelines, documents=documents,
                side=side, statuses=statuses, events=events,
                truth_categories=truth_categories,
                output_categories=output_categories, limit=limit, offset=offset,
            ),
            by,
        ).model_dump(mode="json")  # fmt: skip


__all__ = ["STRUCTURE_TOOLS", "register_structure"]
