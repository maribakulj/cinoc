"""Les lignes d'exécution d'un run (couche 6) : coûts engagés et coûts historiques.

Séparé de l'orchestrateur (budget). Une ligne par unité (pipeline × document) :
l'issue, ce que **ce run** a **engagé** (``usage`` : les étapes qu'il a exécutées —
un run qui ne fait que relire n'engage rien) et, **à part, par run d'origine**, le
coût de production des étapes relues (``historical_usage``). Deux grandeurs, jamais
une somme (A12) ; chaque étape garde le sien (``steps``, ``produced_in``).
"""

from __future__ import annotations

from cinoc.app.archived_ledger import ArchivedLedger
from cinoc.app.filiation import inherited_steps, text_levels
from cinoc.app.unit_ledger import UnitLedger
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.documents import DocumentRef
from cinoc.domain.pipeline import PipelineSpec
from cinoc.domain.usage import ResourceUsage
from cinoc.evaluation.result import DocumentUsage, HistoricalUsage, StepLine
from cinoc.pipeline.record_digest import record_digest
from cinoc.pipeline.types import DocumentExecution

#: Plafond d'un message d'échec : une explication, pas une trace complète.
MESSAGE_MAX = 1000


def engaged(
    execution: DocumentExecution, ledger: UnitLedger | ArchivedLedger
) -> ResourceUsage:
    """Ce que **ce run** a engagé : les étapes qu'il a exécutées (A12)."""
    total = ResourceUsage()
    for record in execution.steps:
        if record.step_id not in ledger.reread:
            total = total.merged_with(record.usage)
    return total


def historical(
    execution: DocumentExecution, ledger: UnitLedger | ArchivedLedger
) -> tuple[HistoricalUsage, ...]:
    """Le coût de production des étapes relues, **par run d'origine** (triés)."""
    origins: dict[tuple[str, int], ResourceUsage] = {}
    for record in execution.steps:
        if record.step_id in ledger.reread:
            origins[record.produced_in] = origins.get(
                record.produced_in, ResourceUsage()
            ).merged_with(record.usage)
    return tuple(
        HistoricalUsage(produced_in=origin, usage=usage)
        for origin, usage in sorted(origins.items())
    )


def usage_line(
    pipeline: PipelineSpec,
    document: DocumentRef,
    execution: DocumentExecution,
    ledger: UnitLedger | ArchivedLedger,
) -> DocumentUsage:
    """La ligne d'exécution d'une unité : son issue et sa consommation, déduites
    de ses records, et une ligne par étape enregistrée ; chacune dit si sa mise en
    page descend de la vérité terrain du document (``app.filiation``)."""
    layout = document.gt_for(ArtifactType.LAYOUT)
    inherited = inherited_steps(
        pipeline, execution, None if layout is None else layout.content_sha256
    )
    levels = text_levels(pipeline, execution)
    message = execution.message
    if message is not None and len(message) > MESSAGE_MAX:
        message = message[: MESSAGE_MAX - 1] + "…"
    return DocumentUsage(
        document_id=document.id,
        pipeline=pipeline.name,
        usage=engaged(execution, ledger),
        historical_usage=historical(execution, ledger),
        outcome=execution.outcome,
        reason=execution.reason,
        message=message,
        resumed=bool(ledger.reread),
        steps=tuple(
            StepLine(
                step_id=record.step_id,
                outcome=record.outcome,
                reason=record.reason,
                message=record.message,
                usage=record.usage,
                served_models=record.served_models,
                step_issues=record.step_issues,
                line_outcomes=record.line_outcomes,
                reread=record.step_id in ledger.reread,
                produced_in=record.produced_in,
                lookup_key=record.lookup_key,
                record_sha256=record_digest(record),
                layout_inherited=record.step_id in inherited,
                layout_text_level=levels[record.step_id],
            )
            for record in execution.steps
        ),
    )


__all__ = ["MESSAGE_MAX", "engaged", "historical", "usage_line"]
