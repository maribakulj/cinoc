"""La métrique dont l'index des erreurs localise les éditions, par vue (couche 6).

Partagée par l'index (``error_index``), ses pages (``run_pages``) et les parts
d'erreurs d'un run (``error_shares``), qui lisent ainsi **les mêmes** vues et les
mêmes métriques. Un module à part : l'orchestrateur appelle ``error_shares``, et
``error_index`` appelle l'orchestrateur.
"""

from __future__ import annotations

from cinoc.domain.run_spec import RunSpec

#: La métrique dont l'index localise les éditions quand la vue la publie.
INDEXED_METRIC = "cer"
#: À défaut, les CER par région de la VT, dans l'ordre où ils sont retenus →
#: compare-t-elle des groupes de régions ? Le groupe d'abord : il ne compte pas
#: comme erreurs la taille des blocs d'un moteur (D-338).
REGION_METRICS = {"reference_group_cer": True, "reference_region_cer": False}


def indexed_metrics(spec: RunSpec) -> dict[str, str]:
    """Vue → la métrique dont l'index range les éditions (voir le module) ; une vue
    qui n'en note aucune n'y est pas."""
    triage = spec.evaluation.triage
    chosen: dict[str, str] = {}
    for view in spec.evaluation.views:
        if view.rung is not None:
            continue  # un échelon de l'échelle de taux n'a pas d'index (D-451)
        declared = (
            (triage.metric,)
            if triage is not None
            and triage.view == view.name
            and triage.metric in REGION_METRICS
            else ()
        )
        for metric in (INDEXED_METRIC, *declared, *REGION_METRICS):
            if metric in view.metric_names:
                chosen[view.name] = metric
                break
    return chosen


__all__ = ["INDEXED_METRIC", "REGION_METRICS", "indexed_metrics"]
