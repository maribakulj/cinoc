"""Commande ``cinoc mcp`` : démarre le serveur MCP sur un dossier de runs
(couche 8).

Comme ``serve`` pour le web, la commande **est** le transport : elle ne fait
que construire le serveur (``cinoc.interfaces.mcp_server``) et le lancer sur
l'entrée et la sortie standard, où un client MCP (un agent) le pilote. Le SDK
est un extra : sans lui, un message dit lequel installer.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    _SousCommandes = argparse._SubParsersAction[argparse.ArgumentParser]  # noqa: SLF001


def add_mcp_parser(subparsers: _SousCommandes) -> None:
    """``cinoc mcp --reports-dir DIR`` : sa surface."""
    cmd = subparsers.add_parser(
        "mcp",
        help="Serveur MCP sur un dossier de RunResult (stdio, pour un agent ; "
        "extra [mcp]) : en lecture seule, sauf --specs-dir.",
    )
    cmd.add_argument(
        "--reports-dir",
        required=True,
        help="Dossier des RunResult (JSON) que l'agent pourra lire.",
    )
    cmd.add_argument(
        "--specs-dir",
        default=None,
        help="Dossier des specs YAML que l'agent pourra lancer (il n'en écrit "
        "aucune), dans le dossier des rapports ou lui-même. Sans lui, aucun outil "
        "d'action ; refusé en mode public.",
    )
    cmd.add_argument(
        "--budget",
        type=int,
        default=0,
        help="Appels facturés que l'agent peut engager, tous ses runs et toutes leurs "
        "tentatives confondus, "
        "jusqu'à l'arrêt du serveur (défaut 0 : aucun moteur facturé). L'agent ne "
        "peut pas le relever.",
    )
    cmd.set_defaults(handler=run_mcp)


def run_mcp(args: argparse.Namespace) -> int:
    """Lance le serveur jusqu'à la fin de la session du client."""
    reports_dir = Path(args.reports_dir)
    if not reports_dir.is_dir():
        print(f"Erreur : dossier introuvable : {reports_dir}", file=sys.stderr)
        return 1
    actions = None
    if args.specs_dir is not None:
        specs_dir = Path(args.specs_dir)
        refus = _refus_actions(reports_dir, specs_dir, args.budget)
        if refus:
            print(f"Erreur : {refus}", file=sys.stderr)
            return 1
        from cinoc.interfaces._mcp_actions import AgentActions

        actions = AgentActions.build(reports_dir, specs_dir, args.budget)
    try:
        from cinoc.app.security import resolve_public_mode
        from cinoc.interfaces.mcp_server import build_server

        server = build_server(
            reports_dir, actions, public_mode=resolve_public_mode(None)
        )
    except ImportError:
        print(
            "Erreur : SDK MCP non installé (pip install 'cinoc[mcp]').",
            file=sys.stderr,
        )
        return 1
    try:
        server.run("stdio")
    finally:
        if actions is not None:
            # Fin de session : les jobs en vol s'arrêtent coopérativement, ce
            # qu'ils ont payé reste dans leur archive.
            actions.runner.cancel_all()
    return 0


def _refus_actions(reports_dir: Path, specs_dir: Path, budget: int) -> str:
    """Pourquoi les outils d'action ne peuvent pas être ouverts ; ``""`` sinon."""
    from cinoc.app.security import resolve_public_mode

    if resolve_public_mode(None):
        return "mode public : aucun outil d'action (--specs-dir refusé)."
    if not specs_dir.is_dir():
        return f"dossier de specs introuvable : {specs_dir}"
    if not specs_dir.resolve().is_relative_to(reports_dir.resolve()):
        return (
            f"{specs_dir} est hors de {reports_dir} : les images de ses corpus ne "
            "pourraient pas y être relues. Mettez les specs et leurs corpus dans le "
            "dossier des rapports."
        )
    if budget < 0:
        return "--budget est un nombre d'appels, positif ou nul."
    return ""


__all__ = ["add_mcp_parser", "run_mcp"]
