"""``StepLedger`` — le port par lequel l'exécuteur rend chaque étape durable.

L'exécuteur (couche 4) décide **quand** : avant d'exécuter une étape il demande si
un record existe déjà pour sa clé ; à la fin de chaque étape — réussie, coupée,
partielle, en échec ou interrompue — il remet le record. Il ne sait ni **où** ni
**comment** (dossier, blobs, ``fsync``) : c'est le concern de la couche 6
(``app.resume``), qui implémente ce port. Le **mode** (``fresh``, ``resume``,
``rescore``) y vit aussi : l'exécuteur ne le connaît pas.

Sans ledger, l'exécuteur calcule la clé de chaque étape avec les seuls artefacts
qu'elle consomme (:class:`UnboundLedger`) et ne retrouve ni ne conserve rien : un
appel direct, un test.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from cinoc.domain.artifacts import Artifact
from cinoc.domain.pipeline import PipelineStep
from cinoc.pipeline.fingerprint import StepDefinition, lookup_key
from cinoc.pipeline.types import StepRecord


class StepLedger(Protocol):
    """Ce que l'exécuteur demande à la couche qui conserve les records."""

    def key(
        self,
        step: PipelineStep,
        definition: StepDefinition,
        consumed: Sequence[Artifact],
    ) -> str:
        """La ``lookup_key`` de l'étape pour ce document, d'après la définition
        déclarée et les artefacts **consommés** (``consumed``)."""
        ...

    def reads(self, step: PipelineStep) -> tuple[str, ...]:
        """Les SHA-256 triés des octets que le module de ``step`` **lit** pour ce
        document (hook ``files_read``, sinon ``unit_inputs``) : ce que le record
        garde (``reads``). Un emplacement seulement sondé n'en fait pas partie."""
        ...

    def reuse(self, key: str, step: PipelineStep) -> StepRecord | None:
        """Le record à **relire** à la place d'exécuter l'étape, ou ``None``
        (l'étape s'exécute). Selon le mode, il peut aussi lever : relire une
        archive qui ne l'a pas est une erreur, pas une exécution."""
        ...

    def commit(self, record: StepRecord) -> None:
        """Rend le record durable **avant** que l'étape suivante ne démarre."""
        ...


class UnboundLedger:
    """Le ledger de l'exécuteur sans couche 6 : une clé, rien à retrouver, rien à
    conserver. Il n'est pas un mode : c'est l'absence de ledger."""

    def __init__(
        self, pipeline_name: str, document_id: str, repetition_id: int = 0
    ) -> None:
        self._pipeline_name = pipeline_name
        self._document_id = document_id
        self._repetition_id = repetition_id

    def key(
        self,
        step: PipelineStep,  # noqa: ARG002 — contrat StepLedger
        definition: StepDefinition,
        consumed: Sequence[Artifact],
    ) -> str:
        return lookup_key(
            definition,
            pipeline_name=self._pipeline_name,
            document_id=self._document_id,
            consumed=[(a.type.value, a.content_hash or "") for a in consumed],
            unit_inputs=(),
            repetition_id=self._repetition_id,
        )

    def reads(self, step: PipelineStep) -> tuple[str, ...]:  # noqa: ARG002
        return ()

    def reuse(
        self,
        key: str,  # noqa: ARG002 — contrat StepLedger
        step: PipelineStep,  # noqa: ARG002 — contrat StepLedger
    ) -> StepRecord | None:
        return None

    def commit(self, record: StepRecord) -> None:
        return None


__all__ = ["StepLedger", "UnboundLedger"]
