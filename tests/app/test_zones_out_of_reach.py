"""Des zones exclues qu'une notation ne peut pas appliquer (D-437) : un côté
texte ne se situe pas sur la page. Le run est refusé avant le premier appel de
moteur, plutôt que noté avec le texte des zones compté d'un seul côté."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cinoc.adapters.ocr.precomputed import PrecomputedTextAdapter
from cinoc.app.modules.registry import ModuleRegistry, register_default_modules
from cinoc.app.orchestrator import OrchestrationError, run
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.layout import CanonicalLayout, LayoutPage
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.projection import ProjectionSpec
from cinoc.domain.run_spec import RunSpec

_ADAPTER = "precomputed:ocr"
_ZONE = {
    "width": 1000,
    "height": 1500,
    "zones": [{"box": [0, 1000, 1000, 1500], "reason": "illustration"}],
}


def _spec(folder: Path, *, truth: ArtifactType, zones: object) -> RunSpec:
    """Une sortie **texte** (pré-calculée) notée en ``cer`` contre une VT de type
    ``truth`` qui déclare ``zones`` ; une VT de mise en page est projetée."""
    (folder / "d1.png").write_bytes(b"\x89PNG page d1")
    (folder / "d1.ocr.txt").write_text("garde lue", encoding="utf-8")
    if truth == ArtifactType.LAYOUT:
        gt = folder / "d1.gt.json"
        page = LayoutPage(width=1000, height=1500)
        gt.write_text(CanonicalLayout(pages=(page,)).model_dump_json())
    else:
        gt = folder / "d1.gt.txt"
        gt.write_text("garde", encoding="utf-8")
    exclusions = folder / "d1.exclusions.json"
    exclusions.write_text(json.dumps(zones), encoding="utf-8")
    document = DocumentRef(
        id="d1",
        image_uri=str(folder / "d1.png"),
        ground_truths=(
            GroundTruthRef(type=truth, uri=str(gt), exclusions=str(exclusions)),
        ),
    )
    projection = ProjectionSpec(
        source_type=ArtifactType.LAYOUT,
        target_type=ArtifactType.RAW_TEXT,
        projector_name="layout_to_text",
    )
    view = EvaluationView(
        name="texte",
        candidate_types=frozenset({ArtifactType.RAW_TEXT}),
        metric_names=("cer",),
        projections_by_source_type={ArtifactType.LAYOUT: projection},
    )
    step = PipelineStep(
        id="ocr",
        kind="ocr",
        adapter_name=_ADAPTER,
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.RAW_TEXT,),
    )
    return RunSpec(
        corpus=CorpusSpec(name="c", documents=(document,)),
        pipelines=(
            PipelineSpec(name="p", initial_inputs=(ArtifactType.IMAGE,), steps=(step,)),
        ),
        evaluation=EvaluationSpec(views=(view,)),
        adapter_kwargs={_ADAPTER: {"source_label": "ocr"}},
        run_id="zones",
    )


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []
    original = PrecomputedTextAdapter.execute

    def counted(self, inputs, params, context, control):  # noqa: ANN001, ANN202
        seen.append(context.document_id)
        return original(self, inputs, params, context, control)

    monkeypatch.setattr(PrecomputedTextAdapter, "execute", counted)
    return seen


def _run(spec: RunSpec) -> object:
    registry = ModuleRegistry()
    register_default_modules(registry)
    return run(spec, registry=registry, code_version="1.0")


@pytest.mark.parametrize(
    ("truth", "side"),
    [
        (ArtifactType.LAYOUT, "la sortie notée est un texte"),
        (ArtifactType.RAW_TEXT, "la vérité terrain est un texte"),
    ],
)
def test_zones_a_text_side_cannot_honour_refuse_the_run(
    tmp_path: Path, calls: list[str], truth: ArtifactType, side: str
) -> None:
    spec = _spec(tmp_path, truth=truth, zones=_ZONE)
    with pytest.raises(OrchestrationError) as refused:
        _run(spec)
    message = str(refused.value)
    assert "zones exclues" in message and side in message
    assert "d1" in message and "Rien n'a été exécuté" in message
    assert calls == []


def test_a_zone_file_without_zones_is_not_refused(
    tmp_path: Path, calls: list[str]
) -> None:
    """Un fichier qui ne délimite aucune zone n'a rien à appliquer : le run passe."""
    spec = _spec(tmp_path, truth=ArtifactType.RAW_TEXT, zones={**_ZONE, "zones": []})
    _run(spec)
    assert calls == ["d1"]
