"""Régions de la VT manquées, par type de région (QC segmentation Q5c, D-326).

Une colonne oubliée et une publicité écartée sont deux régions de la VT sans
vis-à-vis ; seul le **type déclaré** par la VT les distingue. Il est lu, jamais
deviné, et ramené à un vocabulaire commun.
"""

from __future__ import annotations

import pytest

from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    Region,
)
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.qc_payloads import RegionTypeCounts, RegionTypesPayload
from cinoc.evaluation.region_types import (
    CATEGORIES,
    RegionTypesCollector,
    region_category,
)


@pytest.mark.parametrize(
    ("declared", "category"),
    [
        ("MainZone", "main_text"),
        ("MainZone:column#1", "main_text"),
        ("paragraph", "main_text"),
        ("RunningTitleZone", "running_title"),
        ("RunningTitle", "running_title"),
        ("header", "running_title"),
        ("NumberingZone", "page_number"),
        ("page-number", "page_number"),
        ("Title1", "title"),
        ("heading", "title"),
        ("MarginTextZone", "note"),
        ("footnote", "note"),
        ("Signatures", "signature"),
        ("catch-word", "signature"),
        ("drop-capital", "decoration"),
        ("GraphicZone", "illustration"),
        ("ImageRegion", "illustration"),
        ("picture", "illustration"),
        ("TableRegion", "table"),
        ("SeparatorRegion", "separator"),
        ("TextRegion", "text"),
        ("table", "table"),
        ("advertisement", "advertisement"),
        ("text", "text"),
        ("quelque chose", "other"),
        (None, "untyped"),
        ("  ", "untyped"),
    ],
)
def test_declared_types_map_to_the_common_vocabulary(
    declared: str | None, category: str
) -> None:
    assert region_category(declared) == category
    assert category in CATEGORIES


def _region(rid: str, kind: str | None, x: int, text: str) -> Region:
    box = Geometry(bbox=BBox(x=x, y=100, width=400, height=800))
    return Region(
        id=rid,
        region_type=kind,
        geometry=box,
        lines=(
            Line(
                text=text,
                geometry=Geometry(bbox=BBox(x=x, y=110, width=380, height=40)),
            ),
        ),
    )


def _page(*regions: Region) -> CanonicalLayout:
    return CanonicalLayout(
        pages=(LayoutPage(width=1000, height=1000, regions=regions),)
    )


def _rows(gt: CanonicalLayout, hyp: CanonicalLayout) -> dict[str, RegionTypeCounts]:
    collector = RegionTypesCollector()
    collector.observe("p", DocContext(document_id="d", reference=gt, hypothesis=hyp))
    analysis = collector.build("structure")
    assert analysis is not None and isinstance(analysis.payload, RegionTypesPayload)
    return {row.region_type: row for row in analysis.payload.rows}


def test_a_forgotten_column_and_a_kept_one_are_told_apart() -> None:
    """La VT : une colonne de texte et une publicité ; la sortie n'a que la
    colonne. La publicité est sans paire **et** non couverte, avec ses caractères."""
    gt = _page(
        _region("c", "MainZone", 50, "colonne"),
        _region("pub", "advertisement", 550, "réclame"),
    )
    hyp = _page(_region("x", None, 50, "colonne"))
    rows = _rows(gt, hyp)
    assert rows["main_text"].model_dump() == {
        "pipeline": "p", "region_type": "main_text", "regions": 1,
        "unpaired": 0, "uncovered": 0, "chars": 7, "uncovered_chars": 0,
    }  # fmt: skip
    pub = rows["advertisement"]
    assert (pub.regions, pub.unpaired, pub.uncovered, pub.uncovered_chars) == (
        1, 1, 1, 7,
    )  # fmt: skip


def test_merged_columns_are_unpaired_but_covered() -> None:
    """Deux colonnes fusionnées en une région : aucune n'a de paire (la région
    fusionnée ne ressemble à aucune des deux), aucune n'est oubliée — leur texte
    est dans la sortie."""
    gt = _page(
        _region("a", "MainZone", 50, "un"), _region("b", "MainZone", 550, "deux")
    )
    merged = Region(
        id="m", geometry=Geometry(bbox=BBox(x=40, y=90, width=920, height=820))
    )
    row = _rows(gt, _page(merged))["main_text"]
    assert (row.regions, row.unpaired, row.uncovered) == (2, 2, 0)


def test_rows_follow_the_vocabulary_order() -> None:
    gt = _page(_region("pub", "advertisement", 550, "r"), _region("c", None, 50, "c"))
    collector = RegionTypesCollector()
    collector.observe("p", DocContext(document_id="d", reference=gt, hypothesis=gt))
    analysis = collector.build("structure")
    assert analysis is not None
    assert [r.region_type for r in analysis.payload.rows] == [  # type: ignore[union-attr]
        "advertisement",
        "untyped",
    ]


def test_nothing_observed_builds_nothing() -> None:
    assert RegionTypesCollector().build("structure") is None


def test_a_structure_view_publishes_the_region_types(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """De bout en bout : une vue de mise en page note la sortie, l'analyse
    ``region_types`` en sort, la publicité oubliée nommée."""
    from datetime import UTC, datetime

    from cinoc.domain.artifacts import Artifact, ArtifactType
    from cinoc.domain.corpus import CorpusSpec
    from cinoc.domain.documents import DocumentRef, GroundTruthRef
    from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
    from cinoc.domain.run import RunManifest
    from cinoc.evaluation.registry import MetricRegistry, register_default_metrics
    from cinoc.evaluation.runner import evaluate_run
    from tests.declared_specs import declared_pipeline

    gt = _page(
        _region("c", "MainZone", 50, "colonne"),
        _region("pub", "advertisement", 550, "réclame"),
    )
    hyp = _page(_region("x", None, 50, "colonne"))
    paths = {}
    for name, layout in (("gt", gt), ("hyp", hyp)):
        paths[name] = tmp_path / f"{name}.json"
        paths[name].write_bytes(layout.model_dump_json().encode())
    fixed = datetime(2026, 1, 1, tzinfo=UTC)
    registry = MetricRegistry()
    register_default_metrics(registry)
    result = evaluate_run(
        corpus=CorpusSpec(name="c", documents=(DocumentRef(
            id="d", ground_truths=(
                GroundTruthRef(type=ArtifactType.LAYOUT, uri=str(paths["gt"])),
            ),
        ),)),
        evaluation=EvaluationSpec(views=(EvaluationView(
            name="structure", candidate_types=frozenset({ArtifactType.LAYOUT}),
            metric_names=("region_detection",),
        ),), analyses=("region_types",)),
        pipeline_outputs={"seg": {"d": {"ocr": {ArtifactType.LAYOUT: Artifact(
            id="h", document_id="d", type=ArtifactType.LAYOUT, uri=str(paths["hyp"]),
        )}}}},
        registry=registry,
        manifest=RunManifest(
            run_id="r", corpus_name="c", n_documents=1,
            pipeline_specs=(declared_pipeline("seg"),), code_version="1.0",
            started_at=fixed, completed_at=fixed,
        ),
    )  # fmt: skip
    (analysis,) = [a for a in result.analyses if a.payload.kind == "region_types"]
    rows = {r.region_type: r for r in analysis.payload.rows}  # type: ignore[union-attr]
    assert rows["advertisement"].uncovered == 1 and rows["main_text"].uncovered == 0
