"""Ce que scelle une archive est ce que le run a noté (couche 6, K4, D2).

``seal`` tire les records du **cache** par leur clé ; un cache réécrit depuis (un
second run qui a changé d'avis sous les mêmes clés) ne contient plus ce que le
``RunResult`` a noté. Avant de sceller, chaque ``ObservationId`` du résultat est
**recalculé** depuis l'artefact du record qu'on s'apprête à archiver et la vérité
terrain du corpus : un écart est refusé — une archive contient ce qui a été noté.
"""

from __future__ import annotations

from collections.abc import Mapping

from cinoc.app.archive_check import ArchiveError
from cinoc.app.metric_registry import metric_registry_for
from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.observation import ObservationIdentifier
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.step_reading import scored_artifact, scored_step_id

#: ``{(pipeline, document) : {étape : artefacts de son record}}``.
Outputs = Mapping[tuple[str, str], Mapping[str, Mapping[ArtifactType, Artifact]]]


def check_observations(result: RunResult, spec: RunSpec, outputs: Outputs) -> None:
    """Refuse ``result`` si un ``ObservationId`` n'est pas celui que donnent les
    octets des artefacts de ``outputs`` et ceux des vérités terrain de ``spec``."""
    protocol = (result.manifest.protocol or {}).get("digest")
    if not isinstance(protocol, str):
        return  # un résultat sans protocole publié n'a pas d'identité à confronter
    identifier = ObservationIdentifier(protocol, metric_registry_for(spec))
    views = {view.name: view for view in result.manifest.view_specs}
    pipelines = {p.name: p for p in result.manifest.pipeline_specs}
    documents = {d.id: d for d in spec.corpus.documents}
    for entry in result.documents:
        view, pipeline = views.get(entry.view), pipelines.get(entry.pipeline)
        document = documents.get(entry.document_id)
        if view is None or pipeline is None or document is None:
            continue
        if len(entry.scores) != len(view.metric_names):
            raise ArchiveError(
                f"{entry.pipeline} × {entry.document_id} · vue {entry.view!r} : "
                "scores incohérents avec les métriques de la vue."
            )
        step_id = scored_step_id(view, pipeline)
        by_step = outputs.get((entry.pipeline, entry.document_id), {})
        candidate = scored_artifact(
            view, entry.pipeline, {} if step_id is None else by_step.get(step_id, {})
        )
        for given, recomputed in zip(
            entry.scores,
            identifier.identify(entry.scores, view, document, candidate),
            strict=True,
        ):
            if given.observation_id != recomputed.observation_id:
                raise ArchiveError(
                    f"{entry.pipeline} × {entry.document_id} · vue {entry.view!r} · "
                    f"{given.metric} : l'ObservationId du résultat n'est pas celui des "
                    "octets que le cache contient — le cache a été réécrit depuis ce "
                    "run, ou le résultat n'est pas celui de ce cache."
                )


__all__ = ["check_observations"]
