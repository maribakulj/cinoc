"""Analyses de rangs d'un run : Wilcoxon, Friedman, Nemenyi (couche 3).

Assemble le payload ``rank_analyses`` (``CONTRATS.md`` § 2.1 d, B5) depuis les
observations de l'agrégat **principal** que lit aussi l'inférence appariée
(``evaluation.inference.MetricSeries``) : Wilcoxon par paire sur D^M_AB, Friedman
et Nemenyi à partir de trois pipelines sur D^M_F, pour chaque métrique **établie**
qui a un macro. Les lois de permutation sont dans ``evaluation.rank_tests`` ; le
scalaire ``significance_p`` est la lecture de l'analyse **globale** (``omnibus``).
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import replace
from fractions import Fraction

from cinoc.evaluation.analysis import Analysis
from cinoc.evaluation.inference import InferencePlan, MetricSeries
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


def rank_analyses(
    series: Sequence[MetricSeries], count: int, plan: InferencePlan
) -> list[Analysis]:
    """Wilcoxon par paire (D^M_AB) et, à partir de trois pipelines, Friedman et
    Nemenyi (D^M_F), pour chaque métrique **établie** qui a un macro."""
    out: dict[str, list[RankAnalysisRow]] = {}
    for s in series:
        if not (s.established and s.metric.macro and len(s.pipelines) >= 2):
            continue
        values = {p: exact_values(s, p, count) for p in s.pipelines}
        rows = out.setdefault(s.view, [])
        for a, b in itertools.combinations(s.pipelines, 2):
            both = [
                (x, y)
                for x, y in zip(values[a], values[b], strict=True)
                if x is not None and y is not None
            ]
            result = wilcoxon_test(
                [x - y for x, y in both], seed=plan.seed, draws=plan.draws
            )
            ranks = _mean_ranks([list(pair) for pair in both])
            rows.append(
                _rank_row(
                    s.metric.name,
                    "wilcoxon",
                    (a, b),
                    replace(result, mean_ranks=ranks),
                    plan,
                )
            )
        if len(s.pipelines) >= 3:
            blocks = [
                list(row)
                for row in zip(*(values[p] for p in s.pipelines), strict=True)
                if all(x is not None for x in row)
            ]
            rows.append(
                _rank_row(
                    s.metric.name,
                    "friedman",
                    s.pipelines,
                    friedman_test(blocks, seed=plan.seed, draws=plan.draws),  # type: ignore[arg-type]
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


def omnibus(
    per_pipeline: Mapping[str, Sequence[Fraction | None]], *, seed: int, draws: int
) -> RankResult | None:
    """Le test de rangs **global** sur les observations communes à tous les
    pipelines : Wilcoxon à deux, Friedman au-delà ; ``None`` sous deux pipelines.
    La lecture scalaire (``significance_p``) de ``rank_analyses``."""
    names = sorted(per_pipeline)
    if len(names) < 2:
        return None
    rows = [
        row
        for row in zip(*(per_pipeline[n] for n in names), strict=False)
        if all(x is not None for x in row)
    ]
    if len(names) == 2:
        return wilcoxon_test(
            [r[0] - r[1] for r in rows],  # type: ignore[operator]
            seed=seed,
            draws=draws,
        )
    return friedman_test(rows, seed=seed, draws=draws)  # type: ignore[arg-type]



__all__ = ["exact_values", "omnibus", "rank_analyses"]
