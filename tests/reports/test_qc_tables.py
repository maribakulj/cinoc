"""Les tableaux du contrôle de segmentation (QC segmentation Q8b, D-328) : régions
et pages, lus du ``RunResult`` d'un vrai run, et écrits à côté du CSV."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView, TriageRule
from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    Region,
)
from cinoc.domain.run import RunManifest
from cinoc.evaluation.registry import MetricRegistry, register_default_metrics
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.runner import evaluate_run
from cinoc.interfaces._run_summary import write_csv_exports
from cinoc.reports.qc_tables import segmentation_tables
from tests.declared_specs import declared_pipeline

_FIXED = datetime(2026, 1, 1, tzinfo=UTC)


def _layout(*texts: str) -> CanonicalLayout:
    lines = tuple(
        Line(
            text=t,
            geometry=Geometry(bbox=BBox(x=50, y=100 + 60 * k, width=400, height=40)),
        )
        for k, t in enumerate(texts)
    )
    return CanonicalLayout(pages=(LayoutPage(width=1000, height=1000, regions=(
        Region(id="r1", region_type="MainZone", lines=lines, geometry=Geometry(
            bbox=BBox(x=40, y=90, width=420, height=200),
        )),
    )),))  # fmt: skip


def _result(
    tmp_path: Path,
    *,
    triage: bool = True,
    analyses: tuple[str, ...] = ("region_attribution",),
) -> RunResult:
    """Une page ``btv1b123/f5`` d'une strate et d'un volume : GG perd une ligne,
    VV est parfait."""
    paths = {}
    for name, value in (
        ("gt", _layout("abcde", "fghij")),
        ("GG", _layout("abcde")),
        ("VV", _layout("abcde", "fghij")),
    ):
        paths[name] = tmp_path / f"{name}.json"
        paths[name].write_bytes(value.model_dump_json().encode())
    registry = MetricRegistry()
    register_default_metrics(registry)
    rule = TriageRule(
        view="structure", metric="reference_region_cer", kept="GG", ideal="VV",
        threshold=0.02, confidence=0.95,
    )  # fmt: skip
    return evaluate_run(
        corpus=CorpusSpec(name="c", documents=(DocumentRef(
            id="btv1b123/f5", cluster="btv1b123", metadata={"stratum": "monographie"},
            ground_truths=(
                GroundTruthRef(type=ArtifactType.LAYOUT, uri=str(paths["gt"])),
            ),
        ),)),
        evaluation=EvaluationSpec(
            views=(EvaluationView(
                name="structure", candidate_types=frozenset({ArtifactType.LAYOUT}),
                metric_names=("reference_region_cer",),
            ),),
            analyses=analyses,
            triage=rule if triage else None,
        ),
        pipeline_outputs={p: {"btv1b123/f5": {"ocr": {ArtifactType.LAYOUT: Artifact(
            id=p, document_id="btv1b123/f5", type=ArtifactType.LAYOUT,
            uri=str(paths[p]),
        )}}} for p in ("GG", "VV")},
        registry=registry,
        manifest=RunManifest(
            run_id="r", corpus_name="c", n_documents=1,
            pipeline_specs=(declared_pipeline("GG"), declared_pipeline("VV")),
            code_version="1.0", started_at=_FIXED, completed_at=_FIXED,
        ),
    )  # fmt: skip


def _read(table: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(table)))


def test_the_region_table_has_one_row_per_pipeline_and_region(tmp_path: Path) -> None:
    rows = _read(segmentation_tables(_result(tmp_path))["regions"])
    by_pipeline = {row["pipeline"]: row for row in rows}
    assert set(by_pipeline) == {"GG", "VV"}
    gg = by_pipeline["GG"]
    assert (gg["document_id"], gg["stratum"], gg["cluster"]) == (
        "btv1b123/f5", "monographie", "btv1b123",
    )  # fmt: skip
    assert (gg["page"], gg["region_id"], gg["region_type"]) == ("0", "r1", "main_text")
    # « fghij » et son saut de ligne : 6 éditions sur 11 caractères, 1 ligne manquée.
    assert (gg["chars"], gg["errors"], gg["lines"], gg["missed"]) == (
        "11",
        "6",
        "2",
        "1",
    )
    assert by_pipeline["VV"]["errors"] == "0"


def test_the_page_table_carries_the_label_and_its_rule(tmp_path: Path) -> None:
    (page,) = _read(segmentation_tables(_result(tmp_path))["pages"])
    assert page["document_id"] == "btv1b123/f5" and page["label"] == "resegment"
    assert float(page["cost"]) == pytest.approx(6 / 11)
    assert (page["kept"], page["ideal"], page["resegmented"]) == ("GG", "VV", "")
    assert (page["threshold"], page["confidence"]) == ("0.02", "0.95")


def test_a_run_without_rule_has_no_page_table(tmp_path: Path) -> None:
    assert set(segmentation_tables(_result(tmp_path, triage=False))) == {"regions"}


def test_the_csv_export_writes_the_tables_beside_it(tmp_path: Path) -> None:
    out = tmp_path / "qc.csv"
    write_csv_exports(_result(tmp_path), str(out))
    assert out.is_file()
    assert (tmp_path / "qc.regions.csv").is_file()
    assert (tmp_path / "qc.pages.csv").is_file()
