"""Des zones exclues qu'une notation ne peut pas appliquer (D-437) — couche 3.

Les zones d'une VT (D-322) se situent sur la page : elles ne s'appliquent qu'à une
mise en page. Quand la vue compare deux mises en page, même projetées en texte,
elles sortent des deux côtés avant la projection (``scoring._project_side``). Un
côté **texte** — une VT texte qui déclare des zones, ou une sortie texte face à une
VT qui en a — ne se situe pas : le texte de la sortie dans les zones compterait en
insertions, que la VT n'a plus. Un tel run est refusé avant le premier appel de
moteur, comme une VT illisible (F8), plutôt que noté faux sans le dire.
"""

from __future__ import annotations

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.evaluation import EvaluationView
from cinoc.domain.pipeline import PipelineSpec
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.exclusions import zones_of
from cinoc.evaluation.registry import MetricRegistry
from cinoc.evaluation.scoring import declares_view, ground_truth_of
from cinoc.evaluation.step_reading import scored_step_id


def _scored_type(view: EvaluationView, pipeline: PipelineSpec) -> ArtifactType | None:
    """Le type que la vue note dans ce pipeline, lu sur la spec (``None`` : aucun,
    ou plusieurs, ce que le chargement refuse ailleurs)."""
    step_id = scored_step_id(view, pipeline)
    step = None if step_id is None else pipeline.step_by_id(step_id)
    types = [] if step is None else [
        t for t in step.output_types if t in view.candidate_types
    ]
    return types[0] if len(types) == 1 else None


def unlocatable_zones(spec: RunSpec, registry: MetricRegistry) -> list[str]:
    """Une ligne par (vue, côté, document) où des zones déclarées ne peuvent pas
    s'appliquer. Un fichier de zones illisible n'est pas jugé ici : la VT sera
    ``gt_unreadable`` au chargement."""
    found: dict[str, None] = {}
    for view in spec.evaluation.views:
        reference_types = {
            metric.input_types[0]
            for name in view.metric_names
            if (metric := registry.document_metric(name)) is not None
        }
        texts = sorted(
            pipeline.name
            for pipeline in spec.pipelines
            if declares_view(view, pipeline)
            and _scored_type(view, pipeline) not in (None, ArtifactType.LAYOUT)
        )
        for document in spec.corpus.documents:
            for reference_type in sorted(reference_types, key=lambda t: t.value):
                gt = ground_truth_of(document, view, reference_type)
                if gt is None or gt.exclusions is None:
                    continue
                try:
                    zones = zones_of(gt.exclusions)
                except EvaluationError:
                    continue
                if zones is None or not zones.zones:
                    continue
                where = f"vue {view.name!r}, document {document.id!r}"
                if gt.type != ArtifactType.LAYOUT:
                    found[f"{where} : la vérité terrain est un texte"] = None
                for name in texts:
                    found[
                        f"{where}, pipeline {name!r} : la sortie notée est un texte"
                    ] = None
    return list(found)


__all__ = ["unlocatable_zones"]
