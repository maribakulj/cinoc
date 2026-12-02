"""Analyses de rangs d'un run : Wilcoxon, Friedman, Nemenyi (couche 3).

Assemble le payload ``rank_analyses`` (``CONTRATS.md`` § 2.1 d, B5) depuis les
observations de l'agrégat **principal** que lit aussi l'inférence appariée
(``evaluation.inference.MetricSeries``) : Wilcoxon par paire sur D^M_AB, Friedman
et Nemenyi à partir de trois pipelines sur D^M_F, pour chaque métrique **établie**
qui a un macro. Les lois de permutation sont dans ``evaluation.rank_tests``.
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import replace
from fractions import Fraction

from cinoc.evaluation.analysis import Analysis
from cinoc.evaluation.inference import CorpusUnits, InferencePlan, MetricSeries
from cinoc.evaluation.inference_payloads import (
    NemenyiPair,
    PipelineMeanRank,
    RankAnalysesPayload,
    RankAnalysisRow,
)
from cinoc.evaluation.rank_tests import (
    RankResult,
    friedman_test,
    mid_ranks,
    wilcoxon_test,
)
from cinoc.evaluation.statistics import reference_defines


def exact_values(
    series: MetricSeries, pipeline: str, count: int
) -> list[Fraction | None]:
    """Le scalaire **exact** de chaque document de D^M, ``None`` ailleurs."""
    values: list[Fraction | None] = []
    for stat in series.stats[pipeline][:count]:
        values.append(
            None
            if stat is None or not reference_defines(stat)
            else series.metric.finalize(stat).exact
        )
    return values


def _unit_blocks(
    values: Mapping[str, Sequence[Fraction | None]],
    pipelines: Sequence[str],
    corpus: CorpusUnits,
) -> list[list[Fraction]]:
    """Un bloc par **unité**, une colonne par pipeline : les documents de D^M que tous
    ces pipelines ont, regroupés par grappe déclarée (un document sans grappe est la
    sienne), les unités triées par le plus petit id de document (A10 : jamais l'ordre
    de la spec). La valeur d'une unité est le macro de la grappe selon la pondération
    déclarée (B3) : la moyenne (``cluster``) ou la somme (``document``) des scalaires
    exacts de ses documents — le même nombre de documents pour tous les pipelines."""
    support = [
        i
        for i in range(len(corpus.document_ids))
        if all(values[p][i] is not None for p in pipelines)
    ]
    mean = corpus.weighting == "cluster"
    blocks: list[list[Fraction]] = []
    for group in corpus.groups(support):
        row: list[Fraction] = []
        for pipeline in pipelines:
            total = Fraction(0)
            for i in group:
                found = values[pipeline][i]
                assert found is not None  # support : tous les pipelines ont une valeur
                total += found
            row.append(total / len(group) if mean else total)
        blocks.append(row)
    return blocks


def rank_analyses(
    series: Sequence[MetricSeries], corpus: CorpusUnits, plan: InferencePlan
) -> list[Analysis]:
    """Wilcoxon par paire (D^M_AB) et, à partir de trois pipelines, Friedman et
    Nemenyi (D^M_F), pour chaque métrique **établie** qui a un macro.

    L'unité est le document, ou la **grappe** déclarée : les rangs portent sur les
    agrégats par grappe et l'effectif publié (``n_documents``) est le nombre d'unités.
    """
    count = len(corpus.document_ids)
    out: dict[str, list[RankAnalysisRow]] = {}
    for s in series:
        if not (s.established and s.metric.macro and len(s.pipelines) >= 2):
            continue
        values = {p: exact_values(s, p, count) for p in s.pipelines}
        rows = out.setdefault(s.view, [])
        for a, b in itertools.combinations(s.pipelines, 2):
            both = _unit_blocks(values, (a, b), corpus)
            result = wilcoxon_test(
                [x - y for x, y in both], seed=plan.seed, draws=plan.draws
            )
            rows.append(
                _rank_row(
                    s.metric.name,
                    "wilcoxon",
                    (a, b),
                    replace(result, mean_ranks=_mean_ranks(both)),
                    plan,
                )
            )
        if len(s.pipelines) >= 3:
            blocks = _unit_blocks(values, s.pipelines, corpus)
            rows.append(
                _rank_row(
                    s.metric.name,
                    "friedman",
                    s.pipelines,
                    friedman_test(blocks, seed=plan.seed, draws=plan.draws),
                    plan,
                )
            )
    return [
        Analysis(
            scope="corpus", view=view, payload=RankAnalysesPayload(rows=tuple(rows))
        )
        for view, rows in out.items()
    ]


def _mean_ranks(blocks: Sequence[Sequence[Fraction]]) -> tuple[float, ...]:
    """Le rang moyen de chaque colonne, rangs moyens (ex æquo) dans chaque ligne."""
    if not blocks:
        return ()
    ranks = [mid_ranks(list(row)) for row in blocks]
    return tuple(
        float(sum(r[j] for r in ranks) / len(ranks)) for j in range(len(blocks[0]))
    )


def _rank_row(
    metric: str,
    test: str,
    pipelines: tuple[str, ...],
    result: RankResult,
    plan: InferencePlan,
) -> RankAnalysisRow:
    names = pipelines
    return RankAnalysisRow(
        metric=metric,
        test=test,  # type: ignore[arg-type]
        pipelines=tuple(pipelines),
        p=result.p,
        reason=result.reason,
        n_documents=result.n_documents,
        n_nonzero=result.n_nonzero,
        n_draws=result.n_draws,
        seed=None if result.n_draws is None else plan.seed,
        mean_ranks=tuple(
            PipelineMeanRank(pipeline=name, mean_rank=rank)
            for name, rank in zip(names, result.mean_ranks, strict=False)
        ),
        pairwise=tuple(
            NemenyiPair(a=names[i], b=names[j], p=p)
            for (i, j), p in zip(
                itertools.combinations(range(len(names)), 2),
                result.pairwise,
                strict=False,
            )
        ),
    )


__all__ = ["exact_values", "rank_analyses"]
