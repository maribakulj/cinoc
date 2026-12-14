"""I10 (D-433) : l'éditeur MLflow — un run parent, ses enfants rattachés, chaque
enregistrement copié tel quel ; un run déjà exporté n'est pas exporté deux fois."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from cinoc.adapters.storage.mlflow_store import (
    PARENT_TAG,
    MlflowExportError,
    TrackingRun,
    mlflow_client,
    publish,
)

PARENT = TrackingRun(
    experiment="cinoc · demo",
    run_name="r1",
    parent=None,
    params={"cinoc.run_id": "r1"},
    metrics={},
    tags={"cinoc.kind": "run", "cinoc.run_id": "r1"},
    artifacts={"inference.json": "{}"},
)
CHILD = TrackingRun(
    experiment="cinoc · demo",
    run_name="r1 · p",
    parent="r1",
    params={"pipeline": "p"},
    metrics={"texte/cer": 0.1, "texte/cer.support": 5.0},
    tags={"cinoc.kind": "pipeline", "absent/texte/wer": "non noté"},
    artifacts={},
)


@dataclass
class _Info:
    run_id: str


@dataclass
class _Run:
    info: _Info


@dataclass
class FakeClient:
    """Ce que l'éditeur appelle d'un ``MlflowClient``, enregistré."""

    existing: list[str] = field(default_factory=list)
    calls: list[tuple[Any, ...]] = field(default_factory=list)

    def get_experiment_by_name(self, name: str) -> None:
        self.calls.append(("get_experiment_by_name", name))

    def create_experiment(self, name: str) -> str:
        self.calls.append(("create_experiment", name))
        return "e1"

    def search_runs(self, experiment_ids: list[str], filter_string: str) -> list[_Run]:
        self.calls.append(("search_runs", tuple(experiment_ids), filter_string))
        return [_Run(_Info(run_id)) for run_id in self.existing]

    def create_run(
        self, experiment_id: str, run_name: str, tags: dict[str, str]
    ) -> _Run:
        self.calls.append(("create_run", experiment_id, run_name, dict(tags)))
        return _Run(_Info(f"id-{run_name}"))

    def log_param(self, run_id: str, key: str, value: str) -> None:
        self.calls.append(("log_param", run_id, key, value))

    def log_metric(self, run_id: str, key: str, value: float) -> None:
        self.calls.append(("log_metric", run_id, key, value))

    def set_tag(self, run_id: str, key: str, value: str) -> None:
        self.calls.append(("set_tag", run_id, key, value))

    def log_text(self, run_id: str, text: str, artifact_file: str) -> None:
        self.calls.append(("log_text", run_id, artifact_file, text))

    def log_artifact(self, run_id: str, local_path: str) -> None:
        self.calls.append(("log_artifact", run_id, Path(local_path).name))

    def set_terminated(self, run_id: str) -> None:
        self.calls.append(("set_terminated", run_id))


def test_children_are_attached_to_their_parent() -> None:
    client = FakeClient()
    published = publish((PARENT, CHILD), client)
    assert published.experiment_id == "e1"
    assert published.run_ids == ("id-r1", "id-r1 · p")
    created = [c for c in client.calls if c[0] == "create_run"]
    assert created[0][3] == PARENT.tags
    assert created[1][3] == {**CHILD.tags, PARENT_TAG: "id-r1"}
    assert ("log_metric", "id-r1 · p", "texte/cer", 0.1) in client.calls
    assert ("log_param", "id-r1", "cinoc.run_id", "r1") in client.calls
    assert ("log_text", "id-r1", "inference.json", "{}") in client.calls
    assert [c[1] for c in client.calls if c[0] == "set_terminated"] == [
        "id-r1", "id-r1 · p",
    ]  # fmt: skip


def test_the_report_goes_with_the_parent(tmp_path: Path) -> None:
    report = tmp_path / "r.html"
    report.write_text("<!DOCTYPE html>", encoding="utf-8")
    client = FakeClient()
    publish((PARENT, CHILD), client, report=report)
    assert ("log_artifact", "id-r1", "r.html") in client.calls


def test_a_run_already_exported_is_refused_before_writing() -> None:
    client = FakeClient(existing=["deja"])
    with pytest.raises(MlflowExportError, match="déjà exporté.*deja"):
        publish((PARENT, CHILD), client)
    assert not [c for c in client.calls if c[0] == "create_run"]


def _without_mlflow(monkeypatch: pytest.MonkeyPatch) -> None:
    """MLflow absent, même si un autre test l'a importé (ses sous-modules
    restent sinon dans ``sys.modules``)."""
    for name in ("mlflow", "mlflow.exceptions", "mlflow.tracking"):
        monkeypatch.setitem(sys.modules, name, None)


def test_the_export_turns_the_tracker_telemetry_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MLflow joint ses serveurs en s'important, sauf interdiction : exporter un
    run n'envoie que ce run (le choix explicite d'une personne est gardé)."""
    monkeypatch.delenv("MLFLOW_DISABLE_TELEMETRY", raising=False)
    _without_mlflow(monkeypatch)
    with pytest.raises(MlflowExportError):
        mlflow_client(None)
    assert os.environ["MLFLOW_DISABLE_TELEMETRY"] == "true"
    monkeypatch.setenv("MLFLOW_DISABLE_TELEMETRY", "false")
    with pytest.raises(MlflowExportError):
        mlflow_client(None)
    assert os.environ["MLFLOW_DISABLE_TELEMETRY"] == "false"


def test_without_the_extra_the_refusal_names_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _without_mlflow(monkeypatch)
    with pytest.raises(MlflowExportError, match=r"cinoc\[mlflow\]"):
        mlflow_client(None)


def test_a_real_tracking_store_reads_back_what_was_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Avant l'import : MLflow lance sa télémétrie en s'important (D-433).
    monkeypatch.setenv("MLFLOW_DISABLE_TELEMETRY", "true")
    pytest.importorskip("mlflow")
    # Le magasin fichier, le seul de l'installation minimale (``mlflow-skinny``) :
    # MLflow le garde derrière cette option.
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")
    uri = (tmp_path / "mlruns").as_uri()
    client = mlflow_client(uri)
    published = publish((PARENT, CHILD), client)
    parent = client.get_run(published.run_ids[0])
    child = client.get_run(published.run_ids[1])
    assert parent.data.params == PARENT.params
    assert child.data.metrics == CHILD.metrics
    assert child.data.tags[PARENT_TAG] == parent.info.run_id
    assert child.data.tags["absent/texte/wer"] == "non noté"
    with pytest.raises(MlflowExportError, match="déjà exporté"):
        publish((PARENT, CHILD), client)
