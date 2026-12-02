"""Une ligne d'exécution d'unité de test, **avec ses étapes**.

``DocumentUsage.steps`` est obligatoire (D10) : une unité sans étapes n'existe pas.
Les tests qui posent directement une ligne d'exécution passent par ``unit_usage``,
qui la construit comme l'exécution la rend : une ligne par étape, la consommation de
l'unité sur la dernière, l'issue de l'unité sur la dernière (un échec : les étapes
qui la précèdent sont ``ok``).
"""

from __future__ import annotations

from collections.abc import Sequence

from cinoc.domain.usage import FailureReason, ResourceUsage, StepIssue, UnitOutcome
from cinoc.evaluation.result import DocumentUsage, StepLine


def unit_usage(
    document_id: str,
    pipeline: str,
    usage: ResourceUsage | None = None,
    *,
    steps: Sequence[str] = ("ocr",),
    outcome: UnitOutcome = "ok",
    reason: FailureReason | None = None,
    message: str | None = None,
    resumed: bool = False,
    issues: Sequence[StepIssue] = (),
) -> DocumentUsage:
    """La ligne de l'unité ``(pipeline, document_id)`` aux étapes ``steps``."""
    total = usage if usage is not None else ResourceUsage()
    lines = [
        StepLine(
            step_id=step,
            outcome=outcome if step == steps[-1] else "ok",
            reason=reason if step == steps[-1] else None,
            message=message if step == steps[-1] else None,
            usage=total if step == steps[-1] else ResourceUsage(),
            served_models=(),
            step_issues=tuple(sorted(issues)) if step == steps[-1] else (),
            reread=resumed,
            produced_in=("r", 0),
        )
        for step in steps
    ]
    return DocumentUsage(
        document_id=document_id,
        pipeline=pipeline,
        usage=total,
        outcome=outcome,
        reason=reason,
        message=message,
        resumed=resumed,
        steps=tuple(lines),
    )
