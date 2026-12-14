"""L'incertitude d'un run, telle qu'il la publie (couche 6) — I2, D-425.

Un agent qui ne lit que des moyennes classe deux pipelines voisins comme s'ils
différaient. Le ``RunResult`` publie pourtant l'inférence appariée (Δ, p, p de
Holm, intervalle, unité de rééchantillonnage, famille déclarée) et les analyses
de rangs (Wilcoxon, Friedman, Nemenyi) : ce module **les lit**, filtrées par vue,
métrique et pipelines, sans en recalculer aucune (``CLAUDE.md`` § 12). Une vue
qui n'a rien publié le dit (``views_without``), ce n'est jamais « pas de
différence ».

Chaque ligne porte sa provenance : run, vue, métrique, paire ou pipelines, et le
**statut** sous lequel le nombre a été obtenu — ``confirmatory`` (famille
déclarée avant l'expérience), ``exploratory`` (hors famille, p non corrigée),
``not_estimable`` (et son motif). Aucun booléen « significatif ».
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from cinoc.app.run_query import ObservationQuery, check_query_names
from cinoc.evaluation.inference_payloads import (
    InferenceFamily,
    PairedInferencePayload,
    PairedInferenceRow,
    RankAnalysesPayload,
    RankAnalysisRow,
)
from cinoc.evaluation.result import RunResult


class InferenceQuery(BaseModel):
    """Ce qu'on demande : une vue, une métrique, des pipelines (tous facultatifs).

    ``pipelines`` : un seul nom garde les lignes où il figure ; plusieurs, celles
    dont **tous** les pipelines sont parmi eux."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    view: str | None = None
    metric: str | None = None
    pipelines: tuple[str, ...] = ()


class PairedLine(PairedInferenceRow):
    """Une ligne d'inférence appariée, telle que le run la publie, avec sa vue et
    le α de sa procédure : chaque Δ se lit avec sa vue, sa métrique et sa paire."""

    view: str
    alpha: float


class RankLine(RankAnalysisRow):
    """Une analyse de rangs, telle que le run la publie, avec sa vue."""

    view: str


class InferenceReport(BaseModel):
    """L'inférence publiée qui répond à la question."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    paired: tuple[PairedLine, ...]
    ranks: tuple[RankLine, ...]
    #: Les familles déclarées par la spec (Holm porte sur elles) : ce qu'un
    #: rejet confirmatoire suppose (taille ``m``, unités ``n0_required``).
    families: tuple[InferenceFamily, ...]
    #: Les vues demandées qui n'ont publié **aucune** inférence.
    views_without: tuple[str, ...]


def run_inference(result: RunResult, query: InferenceQuery) -> InferenceReport:
    """Les lignes d'inférence appariée et de rangs de ``result`` qui répondent à
    ``query`` ; une vue, une métrique ou un pipeline inconnu est refusé en le
    nommant (``RunQueryError``)."""
    check_query_names(
        result,
        ObservationQuery(
            view=query.view, metric=query.metric, pipelines=query.pipelines
        ),
    )
    paired: list[PairedLine] = []
    ranks: list[RankLine] = []
    families: tuple[InferenceFamily, ...] = ()
    published: set[str] = set()
    for analysis in result.analyses:
        payload = analysis.payload
        if query.view is not None and analysis.view != query.view:
            continue
        if isinstance(payload, PairedInferencePayload):
            published.add(analysis.view)
            families = families or payload.families
            paired += [
                PairedLine(
                    view=analysis.view, alpha=payload.alpha, **row.model_dump()
                )
                for row in payload.rows
                if _keeps(row.metric, row.pair, query)
            ]
        elif isinstance(payload, RankAnalysesPayload):
            published.add(analysis.view)
            ranks += [
                RankLine(view=analysis.view, **row.model_dump())
                for row in payload.rows
                if _keeps(row.metric, row.pipelines, query)
            ]
    asked = (
        (query.view,)
        if query.view is not None
        else tuple(view.name for view in result.manifest.view_specs)
    )
    return InferenceReport(
        run_id=result.manifest.run_id,
        paired=tuple(paired),
        ranks=tuple(ranks),
        families=families,
        views_without=tuple(v for v in asked if v not in published),
    )


def _keeps(metric: str, pipelines: tuple[str, ...], query: InferenceQuery) -> bool:
    if query.metric is not None and metric != query.metric:
        return False
    if not query.pipelines:
        return True
    if len(query.pipelines) == 1:
        return query.pipelines[0] in pipelines
    return set(pipelines) <= set(query.pipelines)


__all__ = [
    "InferenceQuery",
    "InferenceReport",
    "PairedLine",
    "RankLine",
    "run_inference",
]
