"""La cohérence **arithmétique** d'un ``RunResult`` (K4, ``CONTRATS.md`` § 2.3 e).

Une archive relue est validée **sémantiquement**, pas seulement octet par octet : un
sac altéré puis re-scellé est valide pour BagIt et cohérent pour ses manifestes.
Ici :

- chaque **scalaire** par document égale la finalisation de sa statistique ;
- chaque **agrégat** publié égale la finalisation de la combinaison des
  observations conservées (micro exact, macro, support, couverture), recalculée par
  les fonctions mêmes du runner (``aggregation.publish``).

**Égalité stricte** : arithmétique exacte, une seule conversion flottante ; aucune
tolérance. Un écart, même d'un dernier bit, n'est pas un arrondi — c'est un autre
nombre.
"""

from __future__ import annotations

from cinoc.evaluation.aggregation import (
    cluster_key,
    complete_statistic,
    publish,
)
from cinoc.evaluation.metric import observe
from cinoc.evaluation.registry import MetricRegistry
from cinoc.evaluation.result import MetricScore, RunResult
from cinoc.evaluation.statistics import Counts


def _operational(score: MetricScore) -> Counts | None:
    """La statistique d'une observation dans la qualité opérationnelle : la sortie
    telle que produite (complète, partielle ou tronquée), ou la sortie vide d'une
    unité qui n'a rien rendu ; rien quand la métrique ne s'applique pas."""
    if score.applicability != "applicable":
        return None
    return score.stat or score.stat_partielle or score.stat_vide


def inconsistencies(result: RunResult, registry: MetricRegistry) -> list[str]:
    """Les écarts entre ce que ``result`` publie et ce que ses observations
    donnent : ``[]`` si tout se recalcule exactement."""
    problems: list[str] = []
    for document in result.documents:
        for score in document.scores:
            metric = registry.document_metric(score.metric)
            if metric is None or score.stat is None:
                continue
            scalar = observe(score.stat, metric.finalize)
            if (scalar.value, scalar.scalar_reason, scalar.untruncated_error_rate) != (
                score.value,
                score.scalar_reason,
                score.untruncated_error_rate,
            ):
                problems.append(
                    f"scalaire {document.pipeline} × {document.document_id} · "
                    f"{document.view} · {score.metric} : publié {score.value!r}, "
                    f"recalculé {scalar.value!r}"
                )
    for entry in result.pipelines:
        documents = [
            d
            for d in result.documents
            if (d.pipeline, d.view) == (entry.pipeline, entry.view)
        ]
        clusters = [cluster_key(d.cluster, d.document_id) for d in documents]
        for quality, published in (
            ("conditionnel", entry.conditional_aggregate),
            ("opérationnel", entry.operational_aggregate),
        ):
            for aggregate in published:
                metric = registry.document_metric(aggregate.metric)
                if metric is None:
                    problems.append(f"métrique inconnue : {aggregate.metric!r}")
                    continue
                scores = [
                    next(s for s in d.scores if s.metric == aggregate.metric)
                    for d in documents
                ]
                items = [
                    (index, stat)
                    for index, score in enumerate(scores)
                    if (
                        stat := complete_statistic(score)
                        if quality == "conditionnel"
                        else _operational(score)
                    )
                    is not None
                ]
                expected = publish(
                    metric, items, scores, clusters, entry.cluster_weighting
                )
                if expected != aggregate:
                    problems.append(
                        f"agrégat {quality} {entry.pipeline} · {entry.view} · "
                        f"{aggregate.metric} : publié {aggregate.value!r}, "
                        f"recalculé {expected.value!r}"
                    )
    return problems


__all__ = ["inconsistencies"]
