"""Un corpus QC synthétique de N pages (QC segmentation Q10, D-331) : deux colonnes
de vingt lignes ; la VT, GG (0, 1 ou 2 lignes perdues par colonne), VV (la VT), NN
(une ligne sur sept coupée en deux). Déterministe (graine fixe)."""

from __future__ import annotations

import random
from datetime import UTC, datetime
from pathlib import Path

from cinoc.app.evaluation_views import _STRUCTURE_METRICS, STRUCTURE_VIEW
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
from tests.declared_specs import declared_pipeline

_WORDS = "la mer est grande et le ciel bleu sur les champs de blé doré".split()
_PIPELINES = ("GG", "VV", "NN")
_FIXED = datetime(2026, 1, 1, tzinfo=UTC)


def _box(x: int, y: int, width: int, height: int) -> Geometry:
    return Geometry(bbox=BBox(x=x, y=y, width=width, height=height))


def _layout(
    columns: list[list[str]], *, drop: int = 0, split: bool = False
) -> CanonicalLayout:
    regions = []
    for c, texts in enumerate(columns):
        x = 50 + 500 * c
        lines: list[Line] = []
        for k, text in enumerate(texts[drop:], start=drop):
            y = 100 + 45 * k
            if split and k % 7 == 0:
                lines += [
                    Line(text=text[:20], geometry=_box(x, y, 190, 35)),
                    Line(text=text[20:], geometry=_box(x + 200, y, 200, 35)),
                ]
            else:
                lines.append(Line(text=text, geometry=_box(x, y, 400, 35)))
        regions.append(Region(
            id=f"c{c}", region_type="MainZone", geometry=_box(x - 10, 90, 420, 920),
            lines=tuple(lines),
        ))  # fmt: skip
    return CanonicalLayout(
        pages=(LayoutPage(width=1000, height=1100, regions=tuple(regions)),)
    )


def qc_run(pages: int, root: Path) -> RunResult:
    """Écrit les ``pages`` pages sous ``root`` et rend le ``RunResult`` de la
    campagne (vue structure, analyses QC, règle de tri)."""
    rnd = random.Random(0)
    documents = []
    outputs: dict[str, dict[str, dict[str, dict[ArtifactType, Artifact]]]] = {
        p: {} for p in _PIPELINES
    }
    for i in range(pages):
        columns = [
            [" ".join(rnd.choice(_WORDS) for _ in range(8)) for _ in range(20)]
            for _ in range(2)
        ]
        doc = f"ark{i // 50}/f{i % 50}"
        layouts = {
            "gt": _layout(columns), "GG": _layout(columns, drop=i % 3),
            "VV": _layout(columns), "NN": _layout(columns, split=True),
        }  # fmt: skip
        for name, layout in layouts.items():
            path = root / f"{i}.{name}.json"
            path.write_bytes(layout.model_dump_json().encode())
            if name != "gt":
                outputs[name][doc] = {"ocr": {ArtifactType.LAYOUT: Artifact(
                    id=f"{name}{i}", document_id=doc, type=ArtifactType.LAYOUT,
                    uri=str(path),
                )}}  # fmt: skip
        documents.append(DocumentRef(
            id=doc, cluster=f"ark{i // 50}",
            metadata={"stratum": "monographie" if i % 2 else "presse"},
            ground_truths=(GroundTruthRef(
                type=ArtifactType.LAYOUT, uri=str(root / f"{i}.gt.json"),
            ),),
        ))  # fmt: skip
    registry = MetricRegistry()
    register_default_metrics(registry)
    rule = TriageRule(
        view=STRUCTURE_VIEW, metric="reference_region_cer", kept="GG", ideal="VV",
        resegmented="NN", threshold=0.02, confidence=0.95,
    )  # fmt: skip
    return evaluate_run(
        corpus=CorpusSpec(name="qc", documents=tuple(documents)),
        evaluation=EvaluationSpec(
            views=(EvaluationView(
                name=STRUCTURE_VIEW, candidate_types=frozenset({ArtifactType.LAYOUT}),
                metric_names=_STRUCTURE_METRICS,
            ),),
            analyses=("region_types", "region_attribution"),
            triage=rule,
        ),
        pipeline_outputs=outputs,
        registry=registry,
        manifest=RunManifest(
            run_id="qc", corpus_name="qc", n_documents=pages,
            pipeline_specs=tuple(declared_pipeline(p) for p in _PIPELINES),
            code_version="1.0", started_at=_FIXED, completed_at=_FIXED,
        ),
    )  # fmt: skip
