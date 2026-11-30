"""La filiation d'une mise en page avec la vérité terrain (couche 6, § 2.4 a, d).

Une mise en page qu'un pipeline a **héritée** de la vérité terrain — ``alto_source``
puis une correction, la recette ``alto_corrige`` — ne mesure aucune segmentation :
ses régions *sont* celles de la VT. Une coïncidence d'identifiants n'en prouve rien ;
la filiation est **vérifiée** sur les records de l'unité (``StepRecord``), à deux
conditions, toutes requises, pour la **chaîne d'ancêtres** de l'étape notée (elle
comprise, remontée par ses entrées ``LAYOUT``) :

1. une étape de la chaîne a **consommé les octets** de la vérité terrain du
   document : elle les a lus (``reads`` : les fichiers d'entrée que le module a
   déclarés, par empreinte) ou elle les a publiés tels quels (l'empreinte d'un de
   ses artefacts) — l'empreinte qui fait foi est celle de
   ``GroundTruthRef.content_sha256``, celle de l'``ObservationId`` ;
2. chaque étape de la chaîne est **déclarée** ``preserves_region_ids`` (par son
   module, portée par la définition de son record) ou est un **fan-out**.

Le résultat se lit dans ``StepLine.layout_inherited`` ; l'évaluation le lit et ne
le reconstruit pas. Les deux autres conditions (même id et même page, géométrie
identique) se vérifient région par région, là où se fait l'appariement
(``evaluation.regions``).
"""

from __future__ import annotations

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.layout import ResolvedTextLevel
from cinoc.domain.pipeline import INITIAL_STEP_ID, PipelineSpec
from cinoc.pipeline.types import DocumentExecution, StepRecord


def _chain(spec: PipelineSpec, step_id: str) -> list[str]:
    """``step_id`` et ses ancêtres par les entrées ``LAYOUT`` (``merge_from``
    compris), de l'aval vers l'amont."""
    chain: list[str] = []
    pending = [step_id]
    while pending:
        current = pending.pop()
        if current == INITIAL_STEP_ID or current in chain:
            continue
        chain.append(current)
        step = spec.step_by_id(current)
        if step is None:
            continue
        pending.extend(step.merge_from)
        if ArtifactType.LAYOUT in step.input_types:
            pending.append(spec.source_step(current, ArtifactType.LAYOUT))
    return chain


def _preserves(record: StepRecord) -> bool:
    """L'étape conserve les ids et la géométrie des régions de son entrée : son
    module le déclare, ou c'est un **fan-out**, qui ne fait que remplir les lignes
    des régions qu'on lui donne — il est filial si son entrée l'est, sans que le
    module de reconnaissance ait rien à déclarer (§ 2.4 d, troisième complément)."""
    return record.definition.preserves_region_ids or record.definition.step.fanout


def _consumed(record: StepRecord, ground_truth_sha256: str) -> bool:
    return ground_truth_sha256 in record.reads or any(
        artifact.content_hash == ground_truth_sha256
        for artifact in record.artifacts.values()
    )


def inherited_steps(
    spec: PipelineSpec,
    execution: DocumentExecution,
    ground_truth_sha256: str | None,
) -> frozenset[str]:
    """Les étapes de ``execution`` dont la mise en page descend de la vérité terrain
    (voir le module). ``ground_truth_sha256`` : l'empreinte des octets de la VT
    ``LAYOUT`` du document, ``None`` s'il n'en a pas — aucune filiation."""
    if ground_truth_sha256 is None:
        return frozenset()
    records = {record.step_id: record for record in execution.steps}
    found: set[str] = set()
    for step_id, record in records.items():
        if record.outcome == "failed":
            continue
        chain = [records.get(ancestor) for ancestor in _chain(spec, step_id)]
        if any(r is None or r.outcome == "failed" for r in chain):
            continue
        present = [r for r in chain if r is not None]
        if all(_preserves(r) for r in present) and any(
            _consumed(r, ground_truth_sha256) for r in present
        ):
            found.add(step_id)
    return frozenset(found)


def text_levels(
    spec: PipelineSpec, execution: DocumentExecution
) -> dict[str, ResolvedTextLevel]:
    """Le niveau texte de la mise en page de chaque étape enregistrée, ``inherited``
    résolu : une étape qui le déclare ``inherited`` (elle n'ajoute ni ne retire de
    texte) a le niveau de l'étape dont elle lit la mise en page, remonté le long des
    records. Sans étape amont enregistrée, ou à l'entrée du pipeline : ``present``."""
    records = {record.step_id: record for record in execution.steps}

    def level(step_id: str, seen: frozenset[str]) -> ResolvedTextLevel:
        record = records.get(step_id)
        if record is None or step_id in seen:
            return "present"
        declared = record.definition.layout_text_level
        if declared != "inherited":
            return declared
        step = spec.step_by_id(step_id)
        if step is None or ArtifactType.LAYOUT not in step.input_types:
            return "present"
        return level(spec.source_step(step_id, ArtifactType.LAYOUT), seen | {step_id})

    return {step_id: level(step_id, frozenset()) for step_id in records}


__all__ = ["inherited_steps", "text_levels"]
