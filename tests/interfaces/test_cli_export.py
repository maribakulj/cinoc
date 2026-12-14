"""I10 (D-433) : ``cinoc export mlflow RUN.json`` copie le run dans un suivi
MLflow, avec son rapport ; une seconde copie est refusée."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from cinoc.interfaces.cli import main

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def test_a_run_is_exported_once_with_its_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Avant l'import : MLflow lance sa télémétrie en s'important (D-433).
    monkeypatch.setenv("MLFLOW_DISABLE_TELEMETRY", "true")
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")  # mlflow-skinny
    mlflow = pytest.importorskip("mlflow")
    shutil.copytree(EXAMPLES, tmp_path / "ex")
    report, result = tmp_path / "demo.html", tmp_path / "demo.json"
    config = tmp_path / "ex" / "config.yaml"
    assert main(["run", str(config), "-o", str(report), "--json", str(result)]) == 0
    uri = (tmp_path / "mlruns").as_uri()
    argv = ["export", "mlflow", str(result), "--tracking-uri", uri,
            "--report", str(report)]  # fmt: skip
    assert main(argv) == 0
    printed = capsys.readouterr().out
    assert "Expérience : cinoc · demo · exclude/conditional · " in printed
    client = mlflow.tracking.MlflowClient(tracking_uri=uri)
    (experiment,) = [
        e for e in client.search_experiments() if e.name.startswith("cinoc · ")
    ]
    runs = client.search_runs([experiment.experiment_id])
    parents = [r for r in runs if r.data.tags.get("cinoc.kind") == "run"]
    assert len(parents) == 1 and len(runs) > 1
    files = {f.path for f in client.list_artifacts(parents[0].info.run_id)}
    assert files == {"demo.html", "inference.json"}
    assert main(argv) == 1
    assert "déjà exporté" in capsys.readouterr().err
