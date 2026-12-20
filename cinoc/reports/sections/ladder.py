"""Section échelle de taux : ce que coûte chaque convention (couche 7, D-451).

Lit les vues-échelons du résultat (``view.rung``) : pour chaque vue qui déclare une
échelle, le taux de chaque chaîne à chaque échelon (la vue seule, puis chaque
convention repliée en plus des précédentes), et son rang publié. **Un classement
qui change d'un échelon à l'autre est signalé** : c'est qu'une convention décide
du rang, et le chiffre strict ne suffit plus pour classer. Le rang est le tri
global publié de la vue (``comparison``) ; le test de rangs est celui que le
moteur a calculé pour la vue de l'échelon. Aucun chiffre n'est recalculé ici.
"""

from __future__ import annotations

from cinoc.domain.evaluation import EvaluationView
from cinoc.evaluation.result import MetricScore, RunResult
from cinoc.reports._numbers import localize_decimal
from cinoc.reports.engine_badges import engine_cell, engine_order
from cinoc.reports.html import escape, localized
from cinoc.reports.ladder_views import rung_views
from cinoc.reports.section import Html, SectionContext
from cinoc.reports.sections._inference_text import global_rank_row
from cinoc.reports.sections._tables import global_ranking


def _rate(result: RunResult, view: str, pipeline: str, metric: str) -> float | None:
    for entry in result.pipelines:
        if entry.view == view and entry.pipeline == pipeline:
            score: MetricScore | None = next(
                (s for s in result.principal_aggregate(entry) if s.metric == metric),
                None,
            )
            return None if score is None else score.value
    return None


def _folded(view: EvaluationView) -> tuple[str, ...]:
    """Les conventions que l'échelon replie (rien pour la vue de départ)."""
    return () if view.rung is None else view.rung.conventions


def _moves(before: tuple[str, ...], after: tuple[str, ...]) -> list[str]:
    """Les chaînes dont le rang change, « nom : rang avant → rang après »."""
    return [
        f"{name} : {before.index(name) + 1} → {after.index(name) + 1}"
        for name in after
        if name in before and before.index(name) != after.index(name)
    ]


def _cell(value: float | None, rank: int | None, changed: bool, lang: str) -> str:
    if value is None:
        return '<td class="num-cell muted">—</td>'
    shown = localize_decimal(f"{100 * value:.2f}", lang) + " %"
    position = "" if rank is None else f' <span class="muted">({rank})</span>'
    css = " flagged" if changed else ""
    return (
        f'<td class="num-cell{css}" data-sort="{value:.6f}">{shown}{position}</td>'
    )


def _p_cell(result: RunResult, view: str, metric: str, lang: str) -> str:
    row = global_rank_row(result, view, metric)
    if row is None or row.p is None:
        return '<td class="num-cell muted">—</td>'
    return f'<td class="num-cell">{localize_decimal(f"{row.p:.3f}", lang)}</td>'


def _block(
    result: RunResult,
    base: EvaluationView,
    rungs: list[EvaluationView],
    metric: str,
    lang: str,
) -> str:
    columns = [base, *rungs]
    names = [p.pipeline for p in result.pipelines if p.view == base.name]
    order = engine_order(names)
    rankings = [global_ranking(result, v.name, metric) for v in columns]
    changed = [False] + [
        bool(rankings[i - 1]) and bool(rankings[i]) and rankings[i - 1] != rankings[i]
        for i in range(1, len(columns))
    ]
    head = f"<th>{localized(lang, 'Échelon', 'Rung')}</th>" + "".join(
        f'<th class="num-cell{" flagged" if changed[i] else ""}">'
        + (
            localized(lang, "strict", "strict")
            if i == 0
            else f"+ {escape(_folded(columns[i])[-1])}"
        )
        + "</th>"
        for i in range(len(columns))
    )
    body = []
    for name in names:
        cells = "".join(
            _cell(
                _rate(result, v.name, name, metric),
                rankings[i].index(name) + 1 if name in rankings[i] else None,
                changed[i] and name in rankings[i] and name in rankings[i - 1]
                and rankings[i].index(name) != rankings[i - 1].index(name),
                lang,
            )
            for i, v in enumerate(columns)
        )
        body.append(
            f'<tr><td class="eng-cell">{engine_cell(name, order.get(name, 0))}</td>'
            f"{cells}</tr>"
        )
    th_p = localized(lang, "p du test de rangs", "rank-test p")
    body.append(
        f'<tr class="muted"><td>{th_p}</td>'
        + "".join(_p_cell(result, v.name, metric, lang) for v in columns)
        + "</tr>"
    )
    flags = []
    for i in range(1, len(columns)):
        if changed[i]:
            convention = _folded(columns[i])[-1]
            moves = "; ".join(_moves(rankings[i - 1], rankings[i]))
            flags.append(
                "<p><strong>"
                + localized(
                    lang,
                    f"Le classement change à cet échelon (+ {escape(convention)})",
                    f"The ranking changes at this rung (+ {escape(convention)})",
                )
                + f"</strong> : {escape(moves)}.</p>"
            )
    return (
        f"<h3>{escape(base.name)} — {escape(metric)}</h3>\n"
        '<table class="data">\n<thead><tr>'
        f"{head}</tr></thead>\n<tbody>{''.join(body)}</tbody>\n</table>\n"
        + "".join(flags)
    )


class LadderSection:
    """Le taux de chaque chaîne, convention après convention, et le rang (lecture
    seule des vues-échelons)."""

    name = "ladder"
    requires: tuple[str, ...] = ()

    def render(self, result: RunResult, ctx: SectionContext) -> Html | None:
        rungs = rung_views(result)
        if not rungs:
            return None
        views = {v.name: v for v in result.manifest.view_specs}
        by_base: dict[str, list[EvaluationView]] = {}
        for view in rungs:
            assert view.rung is not None
            by_base.setdefault(view.rung.base, []).append(view)
        blocks = []
        for base_name, steps in by_base.items():
            base = views.get(base_name)
            if base is None:
                continue
            steps.sort(key=lambda v: len(_folded(v)))
            for metric in steps[0].metric_names:
                blocks.append(_block(result, base, steps, metric, ctx.lang))
        if not blocks:
            return None
        title = localized(
            ctx.lang,
            "Ce que coûte chaque convention (échelle de taux)",
            "What each convention costs (rate ladder)",
        )
        intro = localized(
            ctx.lang,
            "<p>Le taux de chaque chaîne quand on replie, <strong>une à une et "
            "cumulativement</strong>, les conventions de l'échelle : chaque colonne "
            "ajoute sa convention aux précédentes, la dernière les replie toutes. "
            "L'écart entre deux colonnes est le coût de la convention ajoutée. Entre "
            "parenthèses, le rang publié de la chaîne ; une colonne ou un rang "
            "<strong>signalé</strong> marque un classement qui change à cet "
            "échelon : le chiffre strict ne dit pas alors laquelle est la meilleure. "
            "Une convention n'est pas un pardon : elle ne replie que deux écritures "
            "d'un même signe, et le chiffre strict reste publié à côté.</p>",
            "<p>The rate of each pipeline when the conventions of the ladder are "
            "folded <strong>one by one, cumulatively</strong>: each column adds its "
            "convention to the previous ones, the last folds them all. The gap "
            "between two columns is the cost of the convention added. In brackets, "
            "the pipeline's published rank; a <strong>flagged</strong> column or "
            "rank marks a ranking that changes at that rung: the strict figure "
            "then does not say which is best. A convention is not a pardon: it only "
            "folds two writings of one sign, and the strict figure stays published "
            "beside it.</p>",
        )
        return Html(f"<h2>{title}</h2>\n{intro}" + "".join(blocks))


__all__ = ["LadderSection"]
