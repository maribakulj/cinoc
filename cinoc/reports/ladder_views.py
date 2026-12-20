"""Les échelons de l'échelle de taux dans un ``RunResult`` (couche 7, D-451).

Un échelon est une vue ordinaire du résultat (``view.rung`` la désigne). Seule la
section « échelle de taux » les lit ; les autres sections ne voient que les vues
déclarées, sans quoi chaque tableau par vue se répéterait à chaque échelon.
"""

from __future__ import annotations

from cinoc.domain.evaluation import EvaluationView
from cinoc.evaluation.result import RunResult


def rung_views(result: RunResult) -> tuple[EvaluationView, ...]:
    """Les vues qui sont des échelons, dans l'ordre du manifeste."""
    return tuple(v for v in result.manifest.view_specs if v.rung is not None)


def without_rungs(result: RunResult) -> RunResult:
    """``result`` sans les échelons : leurs vues, pipelines notés, documents et
    analyses. ``result`` lui-même s'il n'en porte aucun."""
    names = {v.name for v in rung_views(result)}
    if not names:
        return result
    manifest = result.manifest.model_copy(
        update={
            "view_specs": tuple(
                v for v in result.manifest.view_specs if v.name not in names
            )
        }
    )
    return result.model_copy(
        update={
            "manifest": manifest,
            "pipelines": tuple(p for p in result.pipelines if p.view not in names),
            "documents": tuple(d for d in result.documents if d.view not in names),
            "analyses": tuple(a for a in result.analyses if a.view not in names),
        }
    )


__all__ = ["rung_views", "without_rungs"]
