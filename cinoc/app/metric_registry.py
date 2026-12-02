"""Le registre de métriques d'un run (couche 6).

Les métriques du socle, plus ``air`` et ``hcpr`` **reliées à la liste archaïque du
run** (``RunSpec.metadata["archaic_list"]``). Un seul endroit : le run qui note et
la relecture d'une archive qui vérifie ses chiffres lisent la même définition.
"""

from __future__ import annotations

from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.archaic import resolve_archaic_list
from cinoc.evaluation.metrics.archaic import make_air_metric, make_hcpr_metric
from cinoc.evaluation.registry import MetricRegistry, register_default_metrics


def metric_registry_for(spec: RunSpec) -> MetricRegistry:
    """Le registre de métriques de ``spec``, ``air``/``hcpr`` reliés à sa liste."""
    registry = MetricRegistry()
    register_default_metrics(registry)
    _bind_archaic_metrics(registry, spec)
    return registry


def _bind_archaic_metrics(registry: MetricRegistry, spec: RunSpec) -> None:
    """Relie ``air``/``hcpr`` à la liste archaïque du run (``metadata``).

    ``air`` est déjà au registre (liste par défaut) ; on le **relie** à la liste
    effective (no-op si défaut), et on **enregistre ``hcpr``** seulement si une vue
    le demande (liste configurée au plan — cf. ``evaluation_views``). Les deux côtés
    lisent la **même** ``metadata["archaic_list"]`` → ils s'accordent.
    """
    resolved = resolve_archaic_list(spec.metadata.get("archaic_list"))
    registry.register_document_metric(make_air_metric(resolved.chars))
    wants_hcpr = any("hcpr" in view.metric_names for view in spec.evaluation.views)
    if wants_hcpr:
        registry.register_document_metric(make_hcpr_metric(resolved.chars))


__all__ = ["metric_registry_for"]
