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
        help="Serveur MCP en lecture seule sur un dossier de RunResult "
        "(stdio, pour un agent ; extra [mcp]).",
    )
    cmd.add_argument(
        "--reports-dir",
        required=True,
        help="Dossier des RunResult (JSON) que l'agent pourra lire.",
    )
    cmd.set_defaults(handler=run_mcp)


def run_mcp(args: argparse.Namespace) -> int:
    """Lance le serveur jusqu'à la fin de la session du client."""
    reports_dir = Path(args.reports_dir)
    if not reports_dir.is_dir():
        print(f"Erreur : dossier introuvable : {reports_dir}", file=sys.stderr)
        return 1
    try:
        from cinoc.interfaces.mcp_server import build_server

        server = build_server(reports_dir)
    except ImportError:
        print(
            "Erreur : SDK MCP non installé (pip install 'cinoc[mcp]').",
            file=sys.stderr,
        )
        return 1
    server.run("stdio")
    return 0


__all__ = ["add_mcp_parser", "run_mcp"]
