"""Commande ``cinoc inspect`` : regarder des découpages sans vérité terrain (D-419).

Transport mince de :func:`cinoc.app.inspection.inspect_layouts` et de
:func:`cinoc.reports.inspection.render_inspection`. ``--json`` enregistre
l'inspection : posée sous ``<rapports>/inspections/``, ``cinoc serve`` la montre et
une personne y juge chaque découpage (D-422).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from cinoc.adapters.images import thumbnail_data_uri
from cinoc.app.inspection import InspectionError, inspect_layouts, save_inspection
from cinoc.reports.inspection import render_inspection

#: Plus grand côté des images embarquées : une page de presse reste lisible au zoom.
DEFAULT_MAX_PX = 2400


def add_inspect_parser(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],  # noqa: SLF001
) -> None:
    """``cinoc inspect IMAGES --layouts NOM=DOSSIER …``."""
    cmd = subparsers.add_parser(
        "inspect",
        help="Dessine un ou plusieurs découpages sur leurs images, sans vérité "
        "terrain ni note : un HTML à regarder.",
    )
    cmd.add_argument("images", help="Dossier des images.")
    cmd.add_argument(
        "--layouts",
        action="append",
        required=True,
        metavar="NOM=DOSSIER",
        help="Un découpage et son dossier (<image>.layout.json de `cinoc hybrid "
        "--segment-only`, ou ALTO / PAGE <image>.xml) ; répétable.",
    )
    cmd.add_argument(
        "--output", default="inspection.html", help="HTML (défaut : inspection.html)."
    )
    cmd.add_argument(
        "--json",
        default=None,
        metavar="FICHIER",
        help="Enregistre aussi l'inspection (JSON) ; posée sous "
        "<rapports>/inspections/, `cinoc serve` la sert pour juger les découpages.",
    )
    cmd.add_argument("--title", default=None, help="Titre (défaut : le dossier).")
    cmd.add_argument("--lang", choices=("fr", "en"), default="fr", help="Langue.")
    cmd.add_argument(
        "--max-px",
        type=int,
        default=DEFAULT_MAX_PX,
        help=f"Plus grand côté des images embarquées (défaut : {DEFAULT_MAX_PX}).",
    )


def run_inspect(args: argparse.Namespace) -> int:
    """Écrit le HTML ; dit ce qui n'a pas pu être dessiné."""
    views = []
    for value in args.layouts:
        name, sep, folder = value.partition("=")
        if not sep or not name.strip() or not folder:
            raise InspectionError(f"--layouts attend NOM=DOSSIER, reçu {value!r}.")
        views.append((name.strip(), folder))
    if args.max_px < 1:
        raise InspectionError(f"--max-px attend un entier positif, reçu {args.max_px}.")
    title = args.title or Path(args.images).resolve().name
    result = inspect_layouts(args.images, views, title=title)
    images = {
        document: uri
        for document, path in result.images.items()
        if (uri := thumbnail_data_uri(path, max_px=args.max_px)) is not None
    }
    html = render_inspection(
        result.pages,
        images=images,
        notes=[(n.document, n.view, n.detail) for n in result.notes],
        title=title,
        lang=args.lang,
    )
    output = Path(args.output)
    output.write_text(html, encoding="utf-8")
    print(f"{len(result.pages)} page(s), {len(views)} découpage(s) : {output}")
    if args.json:
        save_inspection(result, Path(args.json))
        print(f"Inspection enregistrée : {args.json}")
    for note in result.notes:
        print(f"  {note.document}, {note.view} : {note.detail}")
    return 0


__all__ = ["DEFAULT_MAX_PX", "add_inspect_parser", "run_inspect"]
