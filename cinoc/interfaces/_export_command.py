"""Commande ``cinoc export`` : copier un run vers un suivi d'expériences (couche 8,
I10, D-433).

Transport mince de :func:`cinoc.app.tracking.export_to_mlflow` : la commande lit
ses options, appelle la couche ``app`` et dit ce qui a été écrit. Un seul suivi
pour l'instant, MLflow (extra ``[mlflow]``) ; ``export`` accueillera un autre
outil quand un usage le demandera.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TYPE_CHECKING

from cinoc.app.tracking import export_to_mlflow

if TYPE_CHECKING:  # pragma: no cover
    _SousCommandes = argparse._SubParsersAction[argparse.ArgumentParser]  # noqa: SLF001


def add_export_parser(subparsers: _SousCommandes) -> None:
    """``cinoc export mlflow RUN.json [--tracking-uri URI] [--report r.html]``."""
    cmd = subparsers.add_parser(
        "export",
        help="Copie un run vers un suivi d'expériences (MLflow, extra [mlflow]).",
    )
    targets = cmd.add_subparsers(dest="target", required=True)
    mlflow = targets.add_parser(
        "mlflow",
        help="Un run parent, un enfant par pipeline ; chaque valeur avec ses "
        "effectifs, chaque absence avec son motif.",
    )
    mlflow.add_argument("result", help="Le RunResult JSON à exporter.")
    mlflow.add_argument(
        "--tracking-uri",
        default=None,
        help="Le suivi (défaut : MLFLOW_TRACKING_URI de l'environnement).",
    )
    mlflow.add_argument(
        "--report", default=None, help="Le rapport HTML du run, joint au run parent."
    )
    mlflow.set_defaults(handler=run_export_mlflow)


def run_export_mlflow(args: argparse.Namespace) -> int:
    """Exporte et dit où."""
    published, runs = export_to_mlflow(
        Path(args.result),
        tracking_uri=args.tracking_uri,
        report=Path(args.report) if args.report else None,
    )
    print(f"Expérience : {runs[0].experiment} ({published.experiment_id})")
    for record, run_id in zip(runs, published.run_ids, strict=True):
        print(f"  {record.run_name} → {run_id}")
    return 0


__all__ = ["add_export_parser", "run_export_mlflow"]
