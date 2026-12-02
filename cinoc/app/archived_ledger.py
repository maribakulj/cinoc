"""Le ledger d'une unité d'**archive scellée** (couche 6, K4).

Une archive (``app.archive``) garde les records de chaque unité tels que le run
d'origine les a produits. Les relire ne passe pas par la clé de recherche : celle-ci
dérive de fichiers que la machine d'origine a lus à côté du corpus (une sortie
pré-calculée, un ALTO voisin) et qu'aucune archive ne porte. L'archive **est** le
catalogue de ses records, par unité et par étape ; rien ne s'y cherche, rien ne s'y
écrit, rien ne s'y valide — c'est ``rescore``, sous une définition de protocole qui
peut avoir changé.
"""

from __future__ import annotations

from collections.abc import Sequence

from cinoc.app.unit_ledger import RecordMissing
from cinoc.domain.artifacts import Artifact
from cinoc.domain.pipeline import PipelineStep
from cinoc.pipeline.fingerprint import StepDefinition
from cinoc.pipeline.types import StepRecord


class ArchivedLedger:
    """Implémente ``pipeline.StepLedger`` pour une unité d'archive."""

    def __init__(self, unit: str, records: Sequence[StepRecord]) -> None:
        self._unit = unit
        self._records = {record.step_id: record for record in records}
        self.reread: set[str] = set()

    def key(
        self,
        step: PipelineStep,
        definition: StepDefinition,
        consumed: Sequence[Artifact],  # noqa: ARG002 — contrat StepLedger
    ) -> str:
        record = self._records.get(step.id)
        return record.lookup_key if record is not None else definition.fingerprint

    def reads(self, step: PipelineStep) -> tuple[str, ...]:
        record = self._records.get(step.id)
        return () if record is None else record.reads

    def reuse(self, key: str, step: PipelineStep) -> StepRecord:  # noqa: ARG002
        record = self._records.get(step.id)
        if record is None:
            raise RecordMissing(self._unit, step.id)
        self.reread.add(step.id)
        return record

    def commit(self, record: StepRecord) -> None:
        """Une archive scellée n'est jamais écrite."""


__all__ = ["ArchivedLedger"]
