"""La géométrie des pages les plus coûteuses, pour leur superposition dans le rapport
(QC segmentation Q9b, D-330) — couche 3.

Le rapport ne lit que le ``RunResult`` : pour y dessiner la vérité terrain, la
segmentation gardée (Gallica) et la resegmentation (S) l'une sur l'autre, leur
géométrie doit y être. Toute la géométrie de toutes les pages y serait trop lourde :
seules les :data:`OVERLAY_PAGES` pages les plus coûteuses du tri sont relues, après
lui, depuis les sorties du run et la vérité terrain — et seules leurs **lignes**, au
plus :data:`MAX_BOXES` par calque (``truncated`` le dit).

Les boîtes sont ramenées à une largeur de :data:`FRAME` par les dimensions déclarées de
chaque page, à la même échelle sur les deux axes (les proportions de la page sont
gardées ; Q1 a vérifié la cohérence des repères) : une page sans dimensions n'a pas
de calque. Une sortie illisible perd son calque, avec un
avertissement ; la superposition n'est jamais la perte du run.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.errors import CinocError
from cinoc.domain.evaluation import EvaluationView
from cinoc.domain.layout import CanonicalLayout, Line, Region
from cinoc.domain.pipeline import PipelineSpec
from cinoc.evaluation.analysis import Analysis
from cinoc.evaluation.qc_payloads import (
    OverlayLayer,
    OverlayRole,
    PageOverlay,
    SegmentationOverlaysPayload,
    SegmentationTriagePayload,
)
from cinoc.evaluation.representations import load_representation
from cinoc.evaluation.step_reading import PipelineOutputs, scored_step_id
from cinoc.formats._geometry import geometry_box

logger = logging.getLogger(__name__)

#: Pages superposées au plus, lignes par calque au plus, et côté du repère commun.
OVERLAY_PAGES = 6
MAX_BOXES = 400
FRAME = 1000


def _lines(regions: tuple[Region, ...]) -> Iterator[Line]:
    for region in regions:
        yield from region.lines
        yield from _lines(region.regions)


def _layer(name: str, role: OverlayRole, uri: str) -> OverlayLayer | None:
    try:
        layout = load_representation(uri, ArtifactType.LAYOUT)
    except (CinocError, OSError) as exc:
        logger.warning("[overlays] calque %s illisible : %s", name, exc)
        return None
    if not isinstance(layout, CanonicalLayout) or not layout.pages:
        return None
    page = layout.pages[0]
    if not page.width or not page.height:
        return None
    width = page.width
    boxes: list[tuple[int, int, int, int]] = []
    for line in _lines(page.regions):
        box = geometry_box(line.geometry)
        if box is None:
            continue
        x0, y0, x1, y1 = (v * FRAME // width for v in box)
        boxes.append((x0, y0, x1, y1))
    return OverlayLayer(
        name=name,
        role=role,
        height=page.height * FRAME // width,
        boxes=tuple(boxes[:MAX_BOXES]),
        truncated=len(boxes) > MAX_BOXES,
    )


def overlays_analysis(
    analysis: Analysis,
    view: EvaluationView,
    corpus: CorpusSpec,
    pipeline_specs: Mapping[str, PipelineSpec],
    pipeline_outputs: PipelineOutputs,
) -> Analysis | None:
    """Les calques des pages les plus coûteuses du tri ``analysis`` (voir le
    module) ; ``None`` sans page mesurée."""
    triage = analysis.payload
    if not isinstance(triage, SegmentationTriagePayload):
        return None
    pages = sorted(
        (p for p in triage.pages if p.cost is not None),
        key=lambda p: (-(p.cost or 0.0), p.document_id),
    )[:OVERLAY_PAGES]
    if not pages:
        return None
    documents = {d.id: d for d in corpus.documents}
    chains: list[tuple[OverlayRole, str]] = [("kept", triage.kept)]
    if triage.resegmented:
        chains.append(("resegmented", triage.resegmented))
    steps = {
        name: scored_step_id(view, pipeline_specs[name])
        for _, name in chains
        if name in pipeline_specs
    }
    out = []
    for page in pages:
        layers = []
        truth = documents.get(page.document_id)
        gt = truth.gt_for(ArtifactType.LAYOUT) if truth is not None else None
        if gt is not None and (layer := _layer("truth", "truth", gt.uri)):
            layers.append(layer)
        for role, name in chains:
            by_step = pipeline_outputs.get(name, {}).get(page.document_id, {})
            artifact = by_step.get(steps.get(name) or "", {}).get(ArtifactType.LAYOUT)
            uri = getattr(artifact, "uri", None)
            if uri and (layer := _layer(name, role, uri)):
                layers.append(layer)
        out.append(
            PageOverlay(
                document_id=page.document_id,
                cost=page.cost,
                label=page.label,
                layers=tuple(layers),
            )
        )
    return Analysis(
        scope="corpus",
        view=view.name,
        payload=SegmentationOverlaysPayload(pages=tuple(out)),
    )


__all__ = ["FRAME", "MAX_BOXES", "OVERLAY_PAGES", "overlays_analysis"]
