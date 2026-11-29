"""Ce qu'une vue lit d'une unité : l'étape qu'elle note, et son entrée déclarée.

Une vue note **une étape** de chaque pipeline (``target_step``, sinon l'étape la
plus aval qui déclare un type candidat), lue sur la **spec** et non sur ce qu'une
unité a produit : c'est ce qui permet de dire qu'elle a échoué, ou qu'elle n'a pas
été atteinte (``step_failed``, ``step_not_reached``). Les analyses qui lisent la
sortie d'un pipeline (calibration, correction, décisions, économie) lisent cette
étape et son entrée déclarée (A11, A12) — jamais le pool du pipeline.
"""

from __future__ import annotations

from collections.abc import Mapping

from cinoc.domain.artifacts import Artifact, ArtifactType, StepArtifacts
from cinoc.domain.evaluation import EvaluationView
from cinoc.domain.pipeline import INITIAL_STEP_ID, PipelineSpec
from cinoc.evaluation.correction import CorrectionReading
from cinoc.evaluation.errors import EvaluationError

#: { pipeline: { document: { étape: { type: artefact } } } }
PipelineOutputs = Mapping[str, Mapping[str, StepArtifacts]]


def scored_step_id(view: EvaluationView, pipeline: PipelineSpec) -> str | None:
    """L'étape dont la vue note la sortie, lue sur la **spec**.

    ``view.target_step`` nommée → cette étape. Sinon, l'étape la plus **aval** qui
    **déclare** un type candidat : l'étape finale du pipeline pour cette vue.
    Choisir par *type* produit notait un intermédiaire dès qu'une étape en aval
    reproduisait un type plus « brut » (``… → correction VLM → ordre de lecture
    → projection`` : texte corrigé noté **avant** la remise en ordre, CER 0,8842
    au lieu de 0,8079) — et ne disait rien d'une étape qui n'a rien produit parce
    qu'elle a échoué. Il n'y a plus de précédence par type : une étape qui publie
    plusieurs types candidats rend la vue ambiguë (refusée au chargement pour les
    types déclarés, ici pour ceux qu'un module publierait sans les déclarer).
    """
    if view.target_step is not None:
        return view.target_step
    for step in reversed(pipeline.steps):
        if any(t in view.candidate_types for t in step.output_types):
            return step.id
    return None


def scored_artifact(
    view: EvaluationView,
    pipeline_name: str,
    outputs: Mapping[ArtifactType, Artifact],
) -> Artifact | None:
    """L'artefact que la vue note dans les sorties de son étape, s'il y est."""
    présents = sorted(
        (t for t in outputs if t in view.candidate_types), key=lambda t: t.value
    )
    if len(présents) > 1:
        raise EvaluationError(
            f"vue {view.name!r}, pipeline {pipeline_name!r} : une même étape "
            f"publie plusieurs types candidats ({', '.join(présents)}) — "
            "restreignez 'candidate_types' à celui qui doit être noté."
        )
    return outputs[présents[0]] if présents else None


def scored_outputs(
    scored_ids: Mapping[str, str | None], pipeline_outputs: PipelineOutputs
) -> dict[str, dict[str, tuple[str, Mapping[ArtifactType, Artifact]]]]:
    """``{pipeline: {document: (étape notée, ses sorties)}}`` : ce que la vue note
    de chaque unité qui a atteint son étape."""
    out: dict[str, dict[str, tuple[str, Mapping[ArtifactType, Artifact]]]] = {}
    for pipeline, by_document in pipeline_outputs.items():
        step_id = scored_ids.get(pipeline)
        if step_id is None:
            continue
        for document_id, by_step in by_document.items():
            if step_id in by_step:
                out.setdefault(pipeline, {})[document_id] = (step_id, by_step[step_id])
    return out


#: Les types de texte qu'un correcteur rend.
_TEXT = (ArtifactType.RAW_TEXT, ArtifactType.CORRECTED_TEXT)
#: Ce qui **fait** d'une étape un correcteur : elle déclare l'un de ces types en
#: sortie. Jamais la forme de ses seuls types d'entrée (une projection
#: ``LAYOUT → RAW_TEXT`` n'en est pas un).
_CORRECTOR_OUTPUTS = (ArtifactType.CORRECTED_TEXT, ArtifactType.DECISIONS)
#: Ce qu'un correcteur lit : un texte, ou une mise en page (correcteur structuré).
_CORRECTABLE = (*_TEXT, ArtifactType.LAYOUT)


def correction_readings(
    view: EvaluationView,
    scored_ids: Mapping[str, str | None],
    pipeline_specs: Mapping[str, PipelineSpec],
    pipeline_outputs: PipelineOutputs,
) -> dict[str, dict[str, CorrectionReading]]:
    """Ce que le bilan de correction lit : pour chaque pipeline dont l'étape
    **notée** est un correcteur — elle **déclare** ``CORRECTED_TEXT`` ou
    ``DECISIONS`` en sortie, et son **entrée déclarée** est un texte (``RAW_TEXT``
    ou ``CORRECTED_TEXT``) ou une mise en page —, le « avant » est cette entrée,
    quel que soit son type (A11), le « après » est la sortie notée. Jamais le pool
    du pipeline."""
    readings: dict[str, dict[str, CorrectionReading]] = {}
    for pipeline, by_document in pipeline_outputs.items():
        step_id = scored_ids.get(pipeline)
        spec = pipeline_specs.get(pipeline)
        step = None if spec is None or step_id is None else spec.step_by_id(step_id)
        if step is None or spec is None or step.merge_from:
            continue
        inputs = [t for t in step.input_types if t in _CORRECTABLE]
        corrector = any(t in _CORRECTOR_OUTPUTS for t in step.output_types)
        if not corrector or len(inputs) != 1:
            continue
        if not any(t in _TEXT for t in step.output_types):
            continue
        source = spec.source_step(step.id, inputs[0])
        for document_id, by_step in by_document.items():
            after = scored_artifact(view, pipeline, by_step.get(step.id, {}))
            before = by_step.get(source, {}).get(inputs[0])
            if source == INITIAL_STEP_ID:
                before = None
            readings.setdefault(pipeline, {})[document_id] = CorrectionReading(
                before=before, after=after
            )
    return readings


__all__ = [
    "scored_artifact",
    "correction_readings",
    "scored_outputs",
    "scored_step_id",
]
