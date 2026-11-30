"""Métriques inter-moteurs **statistiques** (scipy) : significativité.

Le scalaire ``significance_p`` est la p du test de rangs **global** — **Wilcoxon**
signé-rangs (2 pipelines) ou **Friedman** (≥ 3) — sur les **observations
communes** (documents de D^M où *tous* les pipelines ont une valeur de l'agrégat
principal : complètes sous ``exclude``, opérationnelles sous ``empty_page``). C'est
une permutation **exacte** (``PermutationMethod`` explicite, jamais ``auto``,
rangs sur ``Fraction``), tirée au-delà de 2^16 permutations ; ``None`` si l'analyse
n'est pas calculée (un seul pipeline, aucune différence). Le calcul est celui de
``evaluation.rank_analyses.omnibus`` — le même que le payload ``rank_analyses`` : un
seul calcul, deux lectures. **Exploratoire** : un test de rangs n'est pas une
hypothèse déclarée (``CONTRATS.md`` § 2.1 d).
"""

from __future__ import annotations

from cinoc.evaluation.context import CrossEngineContext
from cinoc.evaluation.metric import CrossEngineMetric, cross_engine_metric
from cinoc.evaluation.rank_analyses import omnibus


@cross_engine_metric(
    name="significance_p",
    description="p-value d'une différence entre pipelines (permutation des rangs : "
    "Wilcoxon/Friedman).",
)
def significance(ctx: CrossEngineContext) -> tuple[float | None, int]:
    result = omnibus(ctx.per_pipeline, seed=ctx.seed, draws=ctx.draws)
    return (None, 0) if result is None else (result.p, result.n_documents)


#: Socle de métriques inter-moteurs, collecté explicitement par le registre.
CROSS_ENGINE_METRICS: tuple[CrossEngineMetric, ...] = (significance,)

__all__ = ["CROSS_ENGINE_METRICS", "significance"]
