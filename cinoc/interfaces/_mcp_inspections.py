"""Les inspections par MCP (couche 8, I7, D-430) : ce qu'une personne regarde sur
``GET /inspections/{name}`` — la liste des inspections posées sous
``<rapports>/inspections/``, la page d'un document et ses découpages dessinés.
Transport mince : ``app.inspection_page`` dessine, ce module transmet. Les
constats d'agent sur une inspection passent par ``note_add`` (``inspection=``),
avec les statuts d'agent seulement : « découpage bon » reste aux personnes (D-422).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from cinoc.app.inspection import Inspection, InspectionError, load_inspection
from cinoc.app.inspection_page import (
    InspectionQuery,
    InspectionReading,
    inspection_page,
    inspection_summary,
)
from cinoc.app.security import PathSecurityError
from cinoc.interfaces.web.catalog import available_reports, resolve_report
from cinoc.interfaces.web.routers.inspections import INSPECTIONS

if TYPE_CHECKING:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP

INSPECTION_TOOLS: tuple[str, ...] = ("inspections_list", "inspection_image")


def inspection_path(root: Path, name: str) -> Path:
    """Le fichier de l'inspection ``name`` sous ``root/inspections`` ; nom inconnu,
    hors dossier ou fichier qui n'en est pas une : refusé sans distinguer."""
    try:
        path = resolve_report(root / INSPECTIONS, name)
        found = load_inspection(path)
    except PathSecurityError as exc:
        raise InspectionError(f"inspection {name!r} introuvable.") from exc
    if found is None:
        raise InspectionError(f"inspection {name!r} introuvable.")
    return path


def _load(root: Path, name: str) -> Inspection:
    found = load_inspection(inspection_path(root, name))
    assert found is not None  # vérifié par inspection_path
    return found


def register_inspections(server: FastMCP, root: Path, *, page_px: int) -> None:
    """Enregistre les outils d'inspection sur ``server`` (inspections de ``root``)."""
    from mcp.server.fastmcp import Image

    @server.tool()
    def inspections_list() -> list[dict[str, Any]]:
        """Les inspections du dossier : des découpages de pages **sans vérité
        terrain**, à regarder. Pour chacune : son nom (à passer aux autres
        outils), son titre, ses découpages (``views``), ses pages (``documents``)
        et ce qu'elle ne montre pas (``notes`` : découpage absent, zones sans
        position). Aucun chiffre de qualité : rien n'y est noté."""
        listed = []
        for name in available_reports(root / INSPECTIONS):
            try:
                inspection = _load(root, name)
            except InspectionError:
                continue  # un RunResult déposé là, ou un fichier illisible
            listed.append(inspection_summary(name, inspection).model_dump(mode="json"))
        return listed

    @server.tool()
    def inspection_image(
        name: str,
        document: str,
        layers: list[str] | None = None,
        reading: InspectionReading = "category",
    ) -> Any:  # un `Image` du SDK, et le plan sans ses boîtes
        """La page ``document`` de l'inspection, en JPEG réduit (plus grand côté
        1100 px), ses découpages dessinés dessus — tous si ``layers`` est omis,
        aucun si la liste est vide —, colorés par ``category`` de zone ou
        numérotés dans l'``order`` de lecture déclaré. **Aucun statut** : sans
        vérité terrain, rien n'est apparié. Suit le plan : légende (couche, clé,
        couleur, nombre de zones) et ``notes`` (ce que la page ne montre pas)."""
        query = InspectionQuery(
            layers=None if layers is None else tuple(layers), reading=reading
        )
        drawn = inspection_page(_load(root, name), document, query, max_px=page_px)
        if drawn is None:
            raise InspectionError(f"pas d'image lisible pour {document!r}.")
        plan = drawn.plan.model_dump(mode="json", exclude={"boxes"})
        return [Image(data=drawn.jpeg, format="jpeg"), plan]


__all__ = ["INSPECTION_TOOLS", "inspection_path", "register_inspections"]
