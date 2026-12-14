"""L'éditeur MLflow (couche 5, I10, D-433) : écrit dans un suivi d'expériences
les enregistrements que ``app.tracking`` a tirés d'un ``RunResult``.

Il ne calcule rien : un :class:`TrackingRun` est copié tel quel — paramètres,
métriques, étiquettes, artefacts —, un run parent d'abord, puis ses enfants
rattachés par l'étiquette ``mlflow.parentRunId``. Un run Cinoc déjà exporté dans
l'expérience (même ``cinoc.run_id``) est **refusé** avant toute écriture : deux
copies du même run compteraient deux points dans la série.

``mlflow`` est un extra (``pip install 'cinoc[mlflow]'``), importé à l'appel de
:func:`mlflow_client`, jamais au chargement du module ; :func:`publish` ne parle
qu'à un client, qu'un test remplace.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from cinoc.domain.errors import CinocError

logger = logging.getLogger(__name__)

#: L'étiquette par laquelle MLflow rattache un enfant à son parent.
PARENT_TAG = "mlflow.parentRunId"
#: L'étiquette qui identifie le run Cinoc exporté.
RUN_TAG = "cinoc.run_id"


class MlflowExportError(CinocError):
    """Export impossible : extra absent, suivi injoignable, run déjà exporté."""


@dataclass(frozen=True)
class TrackingRun:
    """Un run de suivi : son expérience, son nom, son parent (nom), et ce qui s'y
    écrit. ``artifacts`` : nom de fichier → texte."""

    experiment: str
    run_name: str
    parent: str | None
    params: Mapping[str, str]
    metrics: Mapping[str, float]
    tags: Mapping[str, str]
    artifacts: Mapping[str, str]


@dataclass(frozen=True)
class Published:
    """Ce qui a été écrit : l'expérience et les runs, dans l'ordre reçu."""

    experiment_id: str
    run_ids: tuple[str, ...]


class TrackingClient(Protocol):
    """Ce que :func:`publish` appelle d'un ``mlflow.MlflowClient``."""

    def get_experiment_by_name(self, name: str) -> Any: ...
    def create_experiment(self, name: str) -> str: ...
    def search_runs(self, experiment_ids: list[str], filter_string: str) -> Any: ...
    def create_run(
        self, experiment_id: str, run_name: str, tags: dict[str, str]
    ) -> Any: ...
    def log_param(self, run_id: str, key: str, value: str) -> Any: ...
    def log_metric(self, run_id: str, key: str, value: float) -> Any: ...
    def set_tag(self, run_id: str, key: str, value: str) -> Any: ...
    def log_text(self, run_id: str, text: str, artifact_file: str) -> Any: ...
    def log_artifact(self, run_id: str, local_path: str) -> Any: ...
    def set_terminated(self, run_id: str) -> Any: ...


def mlflow_client(tracking_uri: str | None) -> TrackingClient:
    """Un ``MlflowClient`` sur ``tracking_uri`` (``None`` : celui que configure
    l'environnement, ``MLFLOW_TRACKING_URI``).

    **Sans télémétrie** : MLflow joint ses serveurs dès son import
    (``config.mlflow-telemetry.io``) sauf si ``MLFLOW_DISABLE_TELEMETRY`` le lui
    interdit. Exporter un run ne doit rien envoyer d'autre que ce run, à l'adresse
    choisie : la variable est posée **par défaut** (une personne qui la pose à
    ``false`` garde son choix), et la télémétrie relue si MLflow était déjà importé.
    """
    os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
    try:
        from mlflow.exceptions import (  # type: ignore[import-not-found]
            MlflowException,
        )
        from mlflow.tracking import MlflowClient  # type: ignore[import-not-found]
    except ImportError as exc:
        raise MlflowExportError(
            "MLflow n'est pas installé : pip install 'cinoc[mlflow]'."
        ) from exc
    try:
        from mlflow.telemetry.client import (  # type: ignore[import-not-found]
            set_telemetry_client,
        )
    except ImportError:  # un MLflow sans télémétrie : rien à couper
        logger.info("[mlflow] pas de télémétrie dans cette version de MLflow.")
    else:
        set_telemetry_client()  # type: ignore[no-untyped-call]  # relit la variable
    try:
        client = MlflowClient(tracking_uri=tracking_uri)
    except MlflowException as exc:
        raise MlflowExportError(f"suivi {tracking_uri!r} inutilisable : {exc}") from exc
    return _Guarded(client, MlflowException)


class _Guarded:
    """Un client dont chaque erreur MLflow devient un refus nommé
    (:class:`MlflowExportError`), pas une trace."""

    def __init__(self, client: Any, errors: type[Exception]) -> None:
        self._client = client
        self._errors = errors

    def __getattr__(self, name: str) -> Any:
        call = getattr(self._client, name)

        def guarded(*args: Any, **kwargs: Any) -> Any:
            try:
                return call(*args, **kwargs)
            except self._errors as exc:
                raise MlflowExportError(f"MLflow refuse {name} : {exc}") from exc

        return guarded


def publish(
    runs: Sequence[TrackingRun],
    client: TrackingClient,
    *,
    report: Path | None = None,
) -> Published:
    """Écrit ``runs`` (le parent en premier) ; ``report`` part avec le parent."""
    if not runs or runs[0].parent is not None:
        raise MlflowExportError("un export commence par son run parent.")
    parent = runs[0]
    experiment = client.get_experiment_by_name(parent.experiment)
    experiment_id = (
        client.create_experiment(parent.experiment)
        if experiment is None
        else str(experiment.experiment_id)
    )
    cinoc_run = parent.tags.get(RUN_TAG, parent.run_name)
    found = client.search_runs(
        [experiment_id], filter_string=f"tags.`{RUN_TAG}` = '{_quoted(cinoc_run)}'"
    )
    if found:
        raise MlflowExportError(
            f"run {cinoc_run!r} déjà exporté dans « {parent.experiment} » (run "
            f"MLflow {found[0].info.run_id}) : une seconde copie compterait deux "
            "fois dans la série."
        )
    ids: dict[str, str] = {}
    for record in runs:
        tags = dict(record.tags)
        if record.parent is not None:
            tags[PARENT_TAG] = ids[record.parent]
        run_id = str(
            client.create_run(experiment_id, run_name=record.run_name, tags=tags)
            .info.run_id
        )
        ids[record.run_name] = run_id
        for key, value in record.params.items():
            client.log_param(run_id, key, value)
        for key, number in record.metrics.items():
            client.log_metric(run_id, key, number)
        for name, text in record.artifacts.items():
            client.log_text(run_id, text, artifact_file=name)
        if report is not None and record is parent:
            client.log_artifact(run_id, str(report))
        client.set_terminated(run_id)
    return Published(experiment_id, tuple(ids[r.run_name] for r in runs))


def _quoted(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


__all__ = [
    "PARENT_TAG",
    "RUN_TAG",
    "MlflowExportError",
    "Published",
    "TrackingClient",
    "TrackingRun",
    "mlflow_client",
    "publish",
]
