"""I10 (D-433) : la correspondance pure ``RunResult`` → enregistrements de suivi,
sans MLflow (H3) — exporter, c'est copier : une valeur part avec ses effectifs,
une absence part comme motif, deux séries ne partagent pas une expérience."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from cinoc.app import run
from cinoc.app.demo import demo_run_spec, write_demo_corpus
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.run_inference import InferenceQuery, run_inference
from cinoc.app.tracking import TrackingError, tracking_runs
from cinoc.evaluation.result import MetricScore, RunResult


@pytest.fixture(scope="module")
def result(tmp_path_factory: pytest.TempPathFactory) -> RunResult:
    root = tmp_path_factory.mktemp("tracking")
    registry = ModuleRegistry()
    register_default_modules(registry)
    return run(
        demo_run_spec(write_demo_corpus(root)),
        registry=registry,
        code_version="t",
        paths_root=root,
    )


def test_one_parent_then_one_child_per_pipeline(result: RunResult) -> None:
    parent, *children = tracking_runs(result)
    manifest = result.manifest
    assert parent.run_name == manifest.run_id and parent.parent is None
    assert parent.tags["cinoc.kind"] == "run"
    assert parent.params["cinoc.run_id"] == manifest.run_id
    assert parent.params["code_version"] == "t"
    assert parent.params["corpus_name"] == manifest.corpus_name
    assert parent.params["failure_policy"] == manifest.failure_policy
    pipelines = sorted({entry.pipeline for entry in result.pipelines})
    assert [c.tags["cinoc.pipeline"] for c in children] == pipelines
    assert all(c.parent == parent.run_name for c in children)
    assert {r.experiment for r in (parent, *children)} == {parent.experiment}


def test_every_value_leaves_with_its_counts(result: RunResult) -> None:
    _, *children = tracking_runs(result)
    by_pipeline = {c.tags["cinoc.pipeline"]: c for c in children}
    checked = 0
    for entry in result.pipelines:
        child = by_pipeline[entry.pipeline]
        for score in result.principal_aggregate(entry):
            key = f"{entry.view}/{score.metric}"
            if score.value is None:
                continue
            assert child.metrics[key] == score.value
            assert child.metrics[f"{key}.support"] == score.support
            assert child.metrics[f"{key}.expected"] == score.expected
            checked += 1
    assert checked > 0


def test_an_absence_leaves_as_a_reason_never_as_zero(result: RunResult) -> None:
    entry = result.pipelines[0]
    principal = result.principal_aggregate(entry)
    missing = MetricScore(
        metric=principal[0].metric, support=0, expected=5, coverage={"step_failed": 5}
    )
    field = (
        "operational_aggregate"
        if result.manifest.failure_policy == "empty_page"
        else "conditional_aggregate"
    )
    changed = entry.model_copy(update={field: (missing, *principal[1:])})
    altered = result.model_copy(
        update={"pipelines": (changed, *result.pipelines[1:])}
    )
    _, *children = tracking_runs(altered)
    child = next(c for c in children if c.tags["cinoc.pipeline"] == entry.pipeline)
    key = f"{entry.view}/{missing.metric}"
    assert key not in child.metrics
    assert f"{key}.support" not in child.metrics
    assert child.tags[f"absent/{key}"] == "non noté : step_failed=5 (0 sur 5 attendus)"


def test_two_series_never_share_an_experiment(result: RunResult) -> None:
    views = result.manifest.view_specs
    reprofiled = result.model_copy(
        update={
            "manifest": result.manifest.model_copy(
                update={
                    "view_specs": (
                        views[0].model_copy(update={"normalization_profile": "nfc"}),
                        *views[1:],
                    )
                }
            )
        }
    )
    other_policy = result.model_copy(
        update={
            "manifest": result.manifest.model_copy(
                update={"failure_policy": "empty_page"}
            )
        }
    )
    names = {
        tracking_runs(r)[0].experiment for r in (result, reprofiled, other_policy)
    }
    assert len(names) == 3
    again = result.model_copy(
        update={"manifest": result.manifest.model_copy(update={"run_id": "autre"})}
    )
    assert tracking_runs(again)[0].experiment == tracking_runs(result)[0].experiment


def test_the_inference_leaves_as_a_json_artifact(result: RunResult) -> None:
    parent = tracking_runs(result)[0]
    published = run_inference(result, InferenceQuery()).model_dump(mode="json")
    assert json.loads(parent.artifacts["inference.json"]) == published


def test_a_name_the_tracker_would_mangle_is_refused(result: RunResult) -> None:
    entry = result.pipelines[0]
    renamed = result.model_copy(
        update={
            "pipelines": (
                entry.model_copy(update={"view": "a|b"}),
                *result.pipelines[1:],
            )
        }
    )
    with pytest.raises(TrackingError, match=r"'a\|b'"):
        tracking_runs(renamed)


def test_the_mapping_needs_no_tracker() -> None:
    code = "import sys, cinoc.app.tracking; assert 'mlflow' not in sys.modules"
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
