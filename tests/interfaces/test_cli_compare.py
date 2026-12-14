"""CLI ``compare`` : deux ``RunResult`` JSON → rapport de deltas."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from cinoc.app.results import dump_run_result
from cinoc.domain.run import RunManifest
from cinoc.evaluation.result import MetricScore, PipelineResult, RunResult
from cinoc.interfaces.cli import main

FIXED = datetime(2026, 1, 1, tzinfo=UTC)


def _result(run_id: str, cer: float) -> RunResult:
    manifest = RunManifest(
        run_id=run_id,
        corpus_name="c",
        n_documents=1,
        code_version="1.0",
        started_at=FIXED,
        completed_at=FIXED,
    )
    return RunResult(
        manifest=manifest,
        pipelines=(
            PipelineResult(
                line_outcomes_status=None,
                pipeline="eng",
                view="text",
                conditional_aggregate=(
                    MetricScore(metric="cer", value=cer, support=1),
                ),
            ),
        ),
    )


def test_compare_command_end_to_end(tmp_path: Path) -> None:
    path_a = tmp_path / "a.json"
    path_b = tmp_path / "b.json"
    dump_run_result(_result("A", 0.30), path_a)
    dump_run_result(_result("B", 0.25), path_b)
    output = tmp_path / "diff.html"

    code = main(["compare", str(path_a), str(path_b), "-o", str(output)])

    assert code == 0
    html = output.read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>")
    assert "-0,0500" in html  # amélioration de 0.30 -> 0.25 (décimale FR)


def test_compare_names_each_file_and_speaks_english_on_request(
    tmp_path: Path,
) -> None:
    """Deux runs au même ``run_id`` (une spec relancée) : le rapport nomme le
    fichier de chaque côté — son nom, jamais le chemin de la machine (D5)."""
    (tmp_path / "x").mkdir()
    path_a = tmp_path / "x" / "lundi.json"
    path_b = tmp_path / "mardi.json"
    dump_run_result(_result("run", 0.30), path_a)
    dump_run_result(_result("run", 0.25), path_b)
    output = tmp_path / "diff.html"

    code = main(
        ["compare", str(path_a), str(path_b), "-o", str(output), "--lang", "en"]
    )

    assert code == 0
    html = output.read_text(encoding="utf-8")
    assert "lundi.json" in html and "mardi.json" in html
    assert str(tmp_path) not in html
    assert "-0.0500" in html and '<html lang="en">' in html


def test_compare_names_what_makes_two_runs_incomparable(
    tmp_path: Path, capsys: object
) -> None:
    """I2 (D-425) : un corpus dont l'identité n'est pas publiée, des politiques
    d'échec différentes — dits dans le rapport et à la console, par la même
    définition que l'outil MCP ``compare``."""
    path_a, path_b = tmp_path / "a.json", tmp_path / "b.json"
    dump_run_result(_result("A", 0.30), path_a)
    b = _result("B", 0.25)
    manifest = b.manifest.model_copy(update={"failure_policy": "empty_page"})
    b = b.model_copy(update={"manifest": manifest})
    dump_run_result(b, path_b)
    output = tmp_path / "diff.html"

    assert main(["compare", str(path_a), str(path_b), "-o", str(output)]) == 0

    html = output.read_text(encoding="utf-8")
    assert "même politique d'échec" in html
    assert "identité de son corpus" in html
    err = capsys.readouterr().err  # type: ignore[attr-defined]
    assert "même politique d'échec" in err and "identité de son corpus" in err
