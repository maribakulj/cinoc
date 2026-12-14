"""Round-trip JSON d'un ``RunResult`` (sauvegarde / rechargement)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from cinoc.app.results import RunResultError, dump_run_result, load_run_result
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.evaluation import EvaluationView
from cinoc.domain.pipeline import PipelineSpec
from cinoc.domain.run import RunManifest
from cinoc.evaluation.result import MetricScore, PipelineResult, RunResult

FIXED = datetime(2026, 1, 1, tzinfo=UTC)


def _sample() -> RunResult:
    view = EvaluationView(
        name="text",
        candidate_types=frozenset({ArtifactType.RAW_TEXT}),
        metric_names=("cer",),
    )
    manifest = RunManifest(
        run_id="A",
        corpus_name="c",
        n_documents=1,
        pipeline_specs=(
            PipelineSpec(name="eng", initial_inputs=(ArtifactType.IMAGE,)),
        ),
        view_specs=(view,),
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
                    MetricScore(metric="cer", value=0.25, support=1),
                ),
            ),
        ),
    )


def test_round_trip_preserves_everything(tmp_path: Path) -> None:
    result = _sample()
    path = tmp_path / "r.json"
    dump_run_result(result, path)
    loaded = load_run_result(path)
    assert loaded == result
    assert loaded.manifest.view_specs[0].candidate_types == frozenset(
        {ArtifactType.RAW_TEXT}
    )


def test_load_invalid_raises(tmp_path: Path) -> None:
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(RunResultError):
        load_run_result(tmp_path / "bad.json")


@pytest.mark.parametrize("version", [7.0, "7", "v7", True, None])
def test_a_schema_version_that_is_not_an_integer_is_refused(
    tmp_path: Path, version: object
) -> None:
    """``schema_version`` est un entier **strict** (m5) : ``7.0`` (égal à 7 en
    Python), ``"7"`` et un booléen sont refusés, avec un message qui dit que ce
    n'est pas un entier."""
    import json

    data = json.loads(_sample().model_dump_json())
    data["schema_version"] = version
    path = tmp_path / "r.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(RunResultError, match="pas un entier"):
        load_run_result(path)


def test_the_cache_reads_a_result_once_and_again_when_it_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-426 : un serveur qui relit le même run à chaque question ne le re-valide
    qu'une fois ; un fichier changé (taille, date) est relu."""
    from cinoc.app import results

    reads: list[Path] = []
    real = results.load_run_result

    def counted(path: str | Path) -> RunResult:
        reads.append(Path(path))
        return real(path)

    monkeypatch.setattr(results, "load_run_result", counted)
    path = tmp_path / "r.json"
    dump_run_result(_sample(), path)
    cache = results.RunResultCache(capacity=1)
    first = cache.load(path)
    assert cache.load(path) is first and len(reads) == 1
    other = _sample().model_copy(
        update={"manifest": _sample().manifest.model_copy(update={"run_id": "BB"})}
    )
    dump_run_result(other, path)
    assert cache.load(path).manifest.run_id == "BB" and len(reads) == 2
    # Borné : un autre fichier chasse le premier.
    dump_run_result(_sample(), tmp_path / "s.json")
    cache.load(tmp_path / "s.json")
    cache.load(path)
    assert len(reads) == 4
    with pytest.raises(RunResultError):
        cache.load(tmp_path / "absent.json")
