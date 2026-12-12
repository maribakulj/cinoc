"""Ce que scelle une archive est ce que le run a produit et noté (couche 6, K4, D2).

``seal`` tire les records du **cache** par leur clé ; un cache réécrit depuis (un
second run qui a changé d'avis sous les mêmes clés) ne contient plus ce que le
``RunResult`` décrit. Trois contrôles, tous **refusés**, jamais sautés :

- :func:`check_complete` : le résultat porte de quoi vérifier — protocole publié, une
  ligne par étape qu'a atteinte chaque unité (dans l'ordre du pipeline, jusqu'à un
  échec), et la vue, le pipeline et le document de chaque ligne et de chaque score ;
- :func:`check_record` (D2-bis) : le record de **chaque** étape, notée ou non, a
  l'empreinte canonique (``StepLine.record_sha256``) que le run a publiée ;
- :func:`check_observations` (D2) : chaque ``ObservationId`` se **recalcule** depuis
  l'artefact du record archivé et la vérité terrain du corpus.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping

from cinoc.app.archive_check import ArchiveError
from cinoc.app.metric_registry import metric_registry_for
from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.documents import DocumentRef
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.observation import ObservationIdentifier
from cinoc.evaluation.result import RunResult, StepLine
from cinoc.evaluation.step_reading import scored_artifact, scored_step_id
from cinoc.pipeline.record_digest import record_digest
from cinoc.pipeline.types import StepRecord

logger = logging.getLogger(__name__)


def check_complete(result: RunResult, spec: RunSpec) -> None:
    """Refuse ``result`` s'il manque de quoi vérifier la cohérence de l'archive."""
    manifest = result.manifest
    if not isinstance((manifest.protocol or {}).get("digest"), str):
        raise ArchiveError(
            "le résultat ne publie pas son protocole : rien ne dit ce qu'il a noté, "
            "l'archive n'est pas scellée."
        )
    pipelines = {p.name: p for p in manifest.pipeline_specs}
    views = {v.name for v in manifest.view_specs}
    documents = {d.id for d in spec.corpus.documents}
    for line in result.usage:
        where = f"{line.pipeline} × {line.document_id}"
        pipeline = pipelines.get(line.pipeline)
        if pipeline is None or line.document_id not in documents:
            raise ArchiveError(
                f"{where} : pipeline ou document absent du manifeste ou de la spec."
            )
        expected = [s.id for s in pipeline.steps][: len(line.steps)]
        if [s.step_id for s in line.steps] != expected:
            raise ArchiveError(
                f"{where} : les lignes d'étape ne suivent pas le pipeline "
                f"({[s.step_id for s in line.steps]} au lieu de {expected})."
            )
        if len(line.steps) < len(pipeline.steps) and (
            not line.steps or line.steps[-1].outcome != "failed"
        ):
            raise ArchiveError(f"{where} : une ligne d'étape manque (aucun échec).")
    for entry in result.documents:
        if (
            entry.view not in views
            or entry.pipeline not in pipelines
            or entry.document_id not in documents
        ):
            raise ArchiveError(
                f"{entry.pipeline} × {entry.document_id} · vue {entry.view!r} : vue, "
                "pipeline ou document absent du manifeste ou de la spec."
            )


def check_record(
    where: str, line: StepLine, record: StepRecord
) -> None:
    """Refuse un record du cache qui n'est pas celui que le run a produit ou relu
    pour cette étape : l'empreinte canonique publiée (D2-bis) et le run d'origine
    (``produced_in``, qualification hors empreinte pour le déterminisme, mais une
    archive attribue la production et les coûts historiques au run qu'elle
    contient)."""
    step_id, published = line.step_id, line.record_sha256
    if published is None:
        raise ArchiveError(f"{where} · étape {step_id!r} : record_sha256 non publié.")
    if tuple(record.produced_in) != tuple(line.produced_in):
        raise ArchiveError(
            f"{where} · étape {step_id!r} : cache réécrit par un autre run "
            f"({record.produced_in[0]!r} au lieu de {line.produced_in[0]!r}) : "
            "scellez depuis le cache de ce run."
        )
    if record_digest(record) != published:
        raise ArchiveError(
            f"{where} · étape {step_id!r} : le record du cache n'est pas celui que le "
            "run a produit ou relu (même clé, autre contenu) — le cache a été réécrit "
            "depuis ce run."
        )


def _as_identified(result: RunResult, spec: RunSpec) -> Iterator[DocumentRef]:
    """Les documents de ``spec``, sans les zones exclues que ``result`` déclare sans
    leur empreinte : un run d'avant D-404, reconnu à son manifeste."""
    corpus = result.manifest.corpus
    unhashed = {
        (document.id, truth.type)
        for document in (corpus.documents if corpus is not None else ())
        for truth in document.ground_truths
        if truth.exclusions is not None and truth.exclusions_sha256 is None
    }
    if unhashed:
        logger.warning(
            "[identité] run d'avant D-404 : les zones exclues de %d vérité(s) terrain "
            "n'y sont pas identifiées, leur fichier n'est pas vérifié.",
            len(unhashed),
        )
    for document in spec.corpus.documents:
        truths = tuple(
            truth.model_copy(update={"exclusions": None, "exclusions_sha256": None})
            if (document.id, truth.type) in unhashed
            else truth
            for truth in document.ground_truths
        )
        yield document.model_copy(update={"ground_truths": truths})


#: ``{(pipeline, document) : {étape : artefacts de son record}}``.
Outputs = Mapping[tuple[str, str], Mapping[str, Mapping[ArtifactType, Artifact]]]


def check_observations(result: RunResult, spec: RunSpec, outputs: Outputs) -> None:
    """Refuse ``result`` si un ``ObservationId`` n'est pas celui que donnent les
    octets des artefacts de ``outputs`` et ceux des vérités terrain de ``spec``.

    Un run d'avant D-404 n'a pas identifié les zones exclues de ses vérités terrain :
    ses identités se recalculent comme il les a faites, sans elles (D-420)."""
    protocol = str((result.manifest.protocol or {}).get("digest"))
    identifier = ObservationIdentifier(protocol, metric_registry_for(spec))
    views = {view.name: view for view in result.manifest.view_specs}
    pipelines = {p.name: p for p in result.manifest.pipeline_specs}
    documents = {d.id: d for d in _as_identified(result, spec)}
    for entry in result.documents:
        view, pipeline = views[entry.view], pipelines[entry.pipeline]
        document = documents[entry.document_id]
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


__all__ = ["check_complete", "check_observations", "check_record"]
