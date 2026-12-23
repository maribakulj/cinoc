"""Commande ``cinoc corpus scan`` : un dossier local qui est déjà le corpus.

Transport mince de :func:`cinoc.app.corpus_folder.corpus_from_folder` : le dossier
est lu **en place**, rien n'y est copié ni écrit hormis le YAML du corpus (clé
``corpus``, chemins relatifs au fichier écrit, ``dump_corpus_spec``). Pendant de
``cinoc corpus import``, qui acquiert d'une source et matérialise dans un dossier
neuf ; même lecture en place que ``cinoc corpus qc``, sans son contrôle de
segmentation. Capacité du disque de l'utilisateur, sans pendant web (le dépôt
web, c'est le ZIP).
"""

from __future__ import annotations

import argparse

from cinoc.app.corpus_folder import (
    CLUSTER_COLUMNS,
    corpus_from_folder,
    corpus_yaml_path,
)
from cinoc.app.loader import dump_corpus_spec


def add_scan_parser(
    verbes: argparse._SubParsersAction[argparse.ArgumentParser],  # noqa: SLF001
) -> None:
    """``cinoc corpus scan DOSSIER`` : images et vérités terrain côte à côte."""
    scan = verbes.add_parser(
        "scan",
        help="Lit en place un dossier d'images et de vérités terrain (<nom>.gt.txt, "
        "<nom>.txt, <nom>.gt.xml) et écrit son YAML, sans rien copier.",
    )
    scan.add_argument("dossier", help="Dossier du corpus, lu en place.")
    scan.add_argument(
        "--metadata",
        default=None,
        help="CSV par document : colonne « document », la grappe en « "
        + "» ou « ".join(CLUSTER_COLUMNS)
        + " », et toute autre colonne en métadonnée (« stratum » : la strate).",
    )
    scan.add_argument(
        "--name", default=None, help="Nom du corpus (défaut : le dossier)."
    )
    scan.add_argument(
        "-o",
        "--output",
        default=None,
        help="Fichier YAML du corpus, dans le dossier ou un dossier parent "
        "(défaut : <dossier>/corpus.yaml).",
    )


def run_corpus_scan(args: argparse.Namespace) -> int:
    """Écrit le YAML du corpus lu en place et le résume."""
    cible = corpus_yaml_path(args.dossier, args.output)
    result = corpus_from_folder(args.dossier, name=args.name, metadata=args.metadata)
    sortie = dump_corpus_spec(result.corpus, cible)
    documents = result.corpus.documents
    grappes = {d.cluster for d in documents if d.cluster is not None}
    print(f"{len(documents)} document(s) — corpus « {result.corpus.name} » : {sortie}")
    if grappes:
        print(f"{len(grappes)} grappe(s) déclarée(s) (--metadata).")
    else:
        print(
            "Aucune grappe : chaque document est la sienne. Des documents tirés "
            "d'une même page ou d'un même fascicule se déclarent par --metadata, "
            "sinon les intervalles sont trop étroits."
        )
    if result.without_truth:
        exemples = ", ".join(result.without_truth[:5])
        suite = " …" if len(result.without_truth) > 5 else ""
        print(
            f"{len(result.without_truth)} document(s) sans vérité terrain (le run "
            f"les lit, sans les noter) : {exemples}{suite}"
        )
    print(
        "Notez des sorties existantes sans spec : cinoc run "
        f"{sortie} --recipe ocr_simple --brick ocr=precomputed "
        "--set ocr.source_label=<label>  (<nom>.<label>.txt à côté de chaque image)."
    )
    return 0
