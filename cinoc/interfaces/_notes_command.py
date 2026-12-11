"""Commande ``cinoc notes`` : le carnet de revue d'un run (couche 8).

Transport mince de ``cinoc.app.notebook`` — la même capacité que la page
Document et les outils MCP ``notes_*`` (D-410). Deux verbes :

* ``add`` écrit une note de **personne** (statut, texte, ou verdict sur un
  constat d'agent) ; les règles (statuts réservés, noms du run) sont celles de
  ``app`` ;
* ``list`` relit les notes, dans l'ordre écrit.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import TYPE_CHECKING

from cinoc.app.notebook import STATUSES, NoteInput, add_note, list_notes

if TYPE_CHECKING:  # pragma: no cover
    _SousCommandes = argparse._SubParsersAction[argparse.ArgumentParser]  # noqa: SLF001


def add_notes_parser(subparsers: _SousCommandes) -> None:
    """``cinoc notes add|list`` : leur surface."""
    cmd = subparsers.add_parser(
        "notes",
        help="Carnet de revue d'un run : statuts, notes, constats d'agent.",
    )
    verbs = cmd.add_subparsers(dest="notes_command", required=True)
    add = verbs.add_parser("add", help="Ajoute une note de personne au carnet.")
    add.add_argument("result", help="RunResult (JSON) du run.")
    add.add_argument("--document", required=True)
    add.add_argument("--view", default=None)
    add.add_argument("--pipeline", default=None)
    add.add_argument("--line", type=int, default=None)
    add.add_argument("--rank", type=int, default=None, help="Rang de l'occurrence.")
    add.add_argument("--status", choices=STATUSES, default=None)
    add.add_argument("--text", default="")
    add.add_argument("--author", default="personne")
    add.add_argument("--answers", type=int, default=None, help="Constat jugé.")
    add.add_argument("--verdict", choices=("juste", "faux"), default=None)
    listing = verbs.add_parser("list", help="Relit les notes du carnet.")
    listing.add_argument("result", help="RunResult (JSON) du run.")
    listing.add_argument("--document", default=None)
    listing.add_argument("--json", action="store_true")
    cmd.set_defaults(handler=run_notes)


def run_notes(args: argparse.Namespace) -> int:
    """Exécute ``cinoc notes`` ; une ``CinocError`` est rapportée par ``main``."""
    result_path = Path(args.result)
    if args.notes_command == "add":
        note = add_note(
            result_path,
            NoteInput(
                author=args.author,
                document=args.document,
                view=args.view,
                pipeline=args.pipeline,
                line=args.line,
                rank=args.rank,
                status=args.status,
                text=args.text,
                answers=args.answers,
                verdict=args.verdict,
            ),
            author_kind="person",
        )
        print(f"Note {note.id} ajoutée ({note.at}).")
        return 0
    notes = list_notes(result_path, args.document)
    if args.json:
        print(json.dumps([n.model_dump(mode="json") for n in notes], indent=2))
        return 0
    for n in notes:
        where = ":".join(
            str(x) for x in (n.document, n.view, n.pipeline, n.line) if x is not None
        )
        said = " · ".join(
            x
            for x in (
                n.stale and "[autre résultat]",
                n.status,
                n.verdict and f"{n.verdict} sur {n.answers}",
                n.text,
                n.evidence and f"{len(n.evidence)} preuve(s)",
            )
            if x
        )
        print(f"#{n.id} {n.at} {n.author_kind}:{n.author} {where} — {said}")
    print(f"{len(notes)} note(s)")
    return 0


__all__ = ["add_notes_parser", "run_notes"]
