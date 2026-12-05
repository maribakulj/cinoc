"""Commande ``cinoc corpus qc`` : lire et contrôler un corpus de contrôle qualité de
la segmentation (QC, Q2, D-318).

Transport mince de :func:`cinoc.app.qc_corpus.qc_corpus` : le corpus est lu **en
place** (des milliers de pages ne se recopient pas), son YAML écrit sous la clé
``corpus`` (``dump_corpus_spec``, chemins relatifs au fichier écrit), et le résultat
du contrôle — pages exclues avec leur motif, VT suspectes de filiation — écrit à
côté, en JSON, et résumé sur la sortie standard. Rien n'est écarté en silence.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from cinoc.app.loader import dump_corpus_spec
from cinoc.app.qc_corpus import LINEAGE_SUSPECT_SHARE, qc_corpus


def add_qc_parser(
    verbes: argparse._SubParsersAction[argparse.ArgumentParser],  # noqa: SLF001
) -> None:
    """``cinoc corpus qc DOSSIER`` : image + ALTO source + VT, page par page."""
    qc = verbes.add_parser(
        "qc",
        help="Lit et contrôle un corpus de contrôle de segmentation (<nom>.png, "
        "ALTO source <nom>.xml, vérité terrain <nom>.gt.xml) et écrit son YAML.",
    )
    qc.add_argument("dossier", help="Dossier du corpus, lu en place.")
    qc.add_argument(
        "--metadata",
        default=None,
        help="CSV par document : colonne « document », « ark » (grappe), et "
        "toute autre colonne en métadonnée (« stratum » : la strate).",
    )
    qc.add_argument("--name", default=None, help="Nom du corpus (défaut : le dossier).")
    qc.add_argument(
        "--output",
        default=None,
        help="Fichier YAML du corpus (défaut : <dossier>/corpus.yaml) ; le contrôle "
        "est écrit à côté, <nom>.controle.json.",
    )


def run_corpus_qc(args: argparse.Namespace) -> int:
    """Écrit le YAML du corpus retenu et le résultat du contrôle, et les résume."""
    result = qc_corpus(args.dossier, metadata=args.metadata, name=args.name)
    sortie = dump_corpus_spec(
        result.corpus, args.output or Path(args.dossier) / "corpus.yaml"
    )
    controle = sortie.with_suffix(".controle.json")
    controle.write_text(
        json.dumps(
            {
                "retenus": len(result.corpus.documents),
                "exclus": [
                    {"document": e.document, "motif": e.reason, "detail": e.detail}
                    for e in result.excluded
                ],
                "seuil_filiation": LINEAGE_SUSPECT_SHARE,
                "filiation_suspecte": [
                    {"document": s.document, "part": round(s.share, 4)}
                    for s in result.lineage_suspects
                ],
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    print(
        f"{len(result.corpus.documents)} page(s) retenue(s) — corpus écrit : {sortie}"
    )
    if result.excluded:
        motifs = Counter(e.reason for e in result.excluded)
        detail = ", ".join(f"{m} {n}" for m, n in sorted(motifs.items()))
        print(f"{len(result.excluded)} page(s) exclue(s) : {detail}")
    if result.lineage_suspects:
        print(
            f"{len(result.lineage_suspects)} vérité(s) terrain suspecte(s) d'avoir "
            f"repris les lignes de la source (≥ {LINEAGE_SUSPECT_SHARE:.0%} de lignes "
            "identiques) : elles jugeraient la source contre elle-même."
        )
    print(f"Détail du contrôle : {controle}")
    return 0
