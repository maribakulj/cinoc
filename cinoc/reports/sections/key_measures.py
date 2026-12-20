"""Section Mesures clés : **socle chiffré neutre** par vue (couche 7).

Le **headline** du rapport : les scores des métriques **établies** de la vue
(CER, WER, cMER… — D-289 : seules celles-là sont classées ; les adaptées et les
exploratoires sont au diagnostic) et la **durée par page** (D-281, D11 : un moteur
25 fois plus lent ne se lisait qu'au mode détaillé), par moteur, en table
**triable** (colonnes annotées du sens de lecture ↓/↑), puis l'**hypothèse
principale** de la vue **telle que la spec l'a déclarée** : Δ, p de changement de
signe exact, p corrigée de Holm, IC par inversion — ou, sans déclaration, la
phrase qui dit qu'aucune inférence confirmatoire n'est publiée. Aucun IC par
moteur : aucune procédure marginale n'est validée (``CONTRATS.md`` § 6.3, R4).

**Aucune décision** : pas de « meilleur » déclaré, pas de recommandation. On trie
par une valeur mesurée, on affiche un fait statistique — l'utilisateur interprète
(remplace l'ancienne « Synthèse » qui nommait un gagnant ; cf. moteur narratif
supprimé §6, anti-hallucination §12). Gatée sur ``cer``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from cinoc.evaluation.inference_payloads import PairedInferenceRow, RankAnalysisRow
from cinoc.evaluation.result import (
    DocumentUsage,
    MetricScore,
    PipelineResult,
    RunResult,
)
from cinoc.reports._numbers import localize_decimal
from cinoc.reports.composition_diff import homonym_hints
from cinoc.reports.engine_badges import engine_cell, engine_order
from cinoc.reports.html import escape, localized, view_label
from cinoc.reports.metric_categories import higher_is_better, is_established
from cinoc.reports.section import Html, SectionContext
from cinoc.reports.sections._inference_text import (
    clusters_declared,
    delta_text,
    exploratory_label,
    families,
    global_rank_row,
    independence_note,
    interval_text,
    omnibus_label,
    p_text,
    paired_rows,
    rank_absence_text,
    reason_text,
    role_label,
    status_label,
    support_label,
    test_unit_label,
)
from cinoc.reports.sections._producer_note import (
    producer_mark,
    producer_matches_of,
    producer_note,
)
from cinoc.reports.sections._profile_text import convention_html
from cinoc.reports.sections._tables import (
    coverage,
    global_ranking,
    global_support,
    in_ranking_order,
    is_displayed,
    ordered_unique,
    other_quality,
    other_quality_legend,
)

_PRIMARY = "cer"
#: Libellé d'en-tête d'une métrique établie (le nom en capitales sinon).
_LABELS: dict[str, str] = {"cmer": "cMER"}


def established_label(metric: str) -> str:
    return _LABELS.get(metric, metric.upper())


@dataclass(frozen=True)
class Durations:
    """Durées par page d'un pipeline : toutes, et séparées selon leur source."""

    all: float
    measured: tuple[float, ...]
    resumed: tuple[float, ...]


def seconds_per_page(usage: tuple[DocumentUsage, ...]) -> dict[str, Durations]:
    """Durée par page de chaque pipeline : Σ durées / n unités.

    Sur les unités **produites** dont la durée est mesurée : une unité en
    échec n'a rien mesuré, et la compter ferait passer une page perdue pour
    une page rapide. Wall-clock de l'exécuteur, une fois par (pipeline ×
    document) — les vues n'ont pas de coût propre. Une unité **reprise** de
    l'archive garde la durée de sa première exécution : séparée de celles que
    ce run a mesurées (D10).
    """
    measured: dict[str, list[float]] = {}
    resumed: dict[str, list[float]] = {}
    for unit in usage:
        duration = unit.usage.duration_seconds
        if unit.outcome != "failed" and duration is not None:
            (resumed if unit.resumed else measured).setdefault(
                unit.pipeline, []
            ).append(duration)
    names = sorted(set(measured) | set(resumed))
    out: dict[str, Durations] = {}
    for name in names:
        values = (*measured.get(name, ()), *resumed.get(name, ()))
        out[name] = Durations(
            all=sum(values) / len(values),
            measured=tuple(measured.get(name, ())),
            resumed=tuple(resumed.get(name, ())),
        )
    return out


def _score(
    result: RunResult, pipeline: PipelineResult, metric: str
) -> MetricScore | None:
    return next(
        (s for s in result.principal_aggregate(pipeline) if s.metric == metric),
        None,
    )


def _val(result: RunResult, pipeline: PipelineResult, metric: str) -> float | None:
    score = _score(result, pipeline, metric)
    return score.value if score is not None else None


class KeyMeasuresSection:
    """Scores standard par moteur (triables) + l'hypothèse principale déclarée."""

    name = "key_measures"
    requires: tuple[str, ...] = (_PRIMARY,)

    def render(self, result: RunResult, ctx: SectionContext) -> Html | None:
        if not any(_val(result, p, _PRIMARY) is not None for p in result.pipelines):
            return None  # gatée sur le CER (cf. ``requires``)
        order = engine_order(p.pipeline for p in result.pipelines)
        lang = ctx.lang
        views = ordered_unique(p.view for p in result.pipelines)
        multi = len(views) > 1
        specs = {v.name: v for v in result.manifest.view_specs}
        durations = seconds_per_page(result.usage)
        blocks: list[str] = []
        for view in views:
            pipes = [p for p in result.pipelines if p.view == view]
            # Les établies seules (D-289), dans l'ordre de la vue.
            cols = [
                s.metric
                for s in result.principal_aggregate(pipes[0])
                if is_established(s.metric)
                and is_displayed(s.metric)
                and any(_val(result, p, s.metric) is not None for p in pipes)
            ]
            if not cols:
                continue
            head = ""
            if multi:
                head = f"<h3>{escape(view_label(view, lang))}</h3>\n"
            # La convention à côté du chiffre (D-285) : un CER ne se lit pas
            # sans sa normalisation.
            spec = specs.get(view)
            if spec is not None:
                head += convention_html(spec, lang)
            blocks.append(
                head
                + self._table(
                    result, pipes, cols, durations, order, lang,
                    homonym_hints(result.manifest),
                )
                + f'<p class="muted">{other_quality_legend(result, lang)}</p>\n'
                + producer_note(result, {p.pipeline for p in pipes}, lang)
                + principal_hypotheses(
                    result, view, order, lang, view_label(view, lang) if multi else None
                )
                + self._rank_test(
                    result, view, lang, view_label(view, lang) if multi else None
                )
            )
        if not blocks:
            return None
        title = localized(lang, "Mesures clés", "Key measures")
        par_vue = (
            localized(
                lang,
                " Chaque vue a ses hypothèses : une inférence ne vaut que pour sa "
                "vue (sa normalisation, ses unités).",
                " Each view has its own hypotheses: an inference holds for its "
                "view only (its normalisation, its units).",
            )
            if multi
            else ""
        )
        time_fr = " — et durée par page" if durations else ""
        time_en = " — and duration per page" if durations else ""
        caption = localized(
            lang,
            "Scores des métriques <strong>établies</strong> par moteur — les "
            "seules classées ; les métriques adaptées et "
            f"exploratoires sont au diagnostic (« Comparaison »){time_fr} "
            "(↓ = plus bas est meilleur · ↑ = plus haut est meilleur). "
            "<strong>Triez</strong> par n'importe quelle colonne. Aucun gagnant "
            "n'est déclaré : les chiffres et l'inférence déclarée sont fournis, "
            f"l'interprétation vous revient.{par_vue}",
            "Scores of the <strong>established</strong> metrics per engine — the "
            "only ones ranked; adapted and exploratory metrics are "
            f"diagnostic (“Engine comparison”){time_en} (↓ = lower is better · "
            "↑ = higher is better). <strong>Sort</strong> by any column. No "
            "winner is declared: figures and the declared inference are provided; "
            f"interpretation is yours.{par_vue}",
        )
        return Html(
            f"<h2>{title}</h2>\n<p class=\"muted\">{caption}</p>\n"
            + "".join(blocks)
            + _duration_note(durations, lang)
        )

    @staticmethod
    def _table(
        result: RunResult,
        pipes: list[PipelineResult],
        cols: list[str],
        durations: dict[str, Durations],
        order: dict[str, int],
        lang: str,
        hints: dict[str, str],
    ) -> str:
        th_engine = localized(lang, "Moteur", "Engine")
        headers = "".join(
            f'<th class="num-cell sortable" aria-sort="none">'
            f'{escape(established_label(m))} {"↑" if higher_is_better(m) else "↓"}</th>'
            for m in cols
        )
        if durations:
            tip = localized(
                lang,
                "Durée par page : Σ durées wall-clock des unités "
                "produites / leur nombre (une unité en échec n'est pas comptée).",
                "Duration per page: Σ wall-clock durations of the units "
                "produced / their number (a failed unit is not counted).",
            )
            headers += (
                f'<th class="num-cell sortable" aria-sort="none" '
                f'title="{escape(tip)}">{localized(lang, "s/page", "s/page")} '
                "↓</th>"
            )
        # Le tri est celui du **support global** (B7) : les valeurs affichées sont
        # celles de chaque pipeline sur son propre support, dont l'ordre ne
        # compose pas un classement (D7).
        view = pipes[0].view
        producer = producer_matches_of(result)
        ranked = in_ranking_order(pipes, global_ranking(result, view, _PRIMARY))
        body: list[str] = []
        for p in ranked:
            cells = ""
            for m in cols:
                score = _score(result, p, m)
                v = score.value if score is not None else None
                cov = coverage(score, lang) if score is not None else ""
                other = other_quality(result, p, m, lang)
                if v is None:
                    cells += f'<td class="disp muted">—{cov}{other}</td>'
                else:
                    disp = localize_decimal(f"{v:.4f}", lang)
                    cells += (
                        f'<td class="disp" data-sort="{v:.6f}">'
                        f"{disp}{cov}{other}</td>"
                    )
            if durations:
                timing = durations.get(p.pipeline)
                if timing is None:
                    cells += '<td class="disp muted">—</td>'
                else:
                    seconds = timing.all
                    disp = localize_decimal(f"{seconds:.1f}", lang)
                    # ↺ : au moins une durée relue de l'archive (note dessous).
                    mark = " ↺" if timing.resumed else ""
                    cells += (
                        f'<td class="disp" data-sort="{seconds:.6f}">'
                        f"{disp}{mark}</td>"
                    )
            badge = engine_cell(
                p.pipeline, order.get(p.pipeline, 0), hints.get(p.pipeline, "")
            )
            mark = producer_mark(producer.get(p.pipeline), lang)
            body.append(f'<tr><td class="eng-cell">{badge}{mark}</td>{cells}</tr>')
        return (
            '<table class="data sortable">\n<thead><tr>'
            f"<th>{th_engine}</th>{headers}</tr></thead>\n"
            f"<tbody>{''.join(body)}</tbody>\n</table>\n"
        )

    @staticmethod
    def _rank_test(
        result: RunResult, view: str, lang: str, label: str | None = None
    ) -> str:
        """L'analyse de rangs **globale** du CER, telle que le payload la dit : le
        test, sa p (non corrigée : ce n'est pas une hypothèse déclarée) et, à côté,
        le CER macro **par document** de chaque moteur sur le support du test — ou
        le motif pour lequel rien n'a été calculé."""
        view_word = localized(lang, "vue", "view")
        if label is None:
            scope = ""
        elif lang == "fr":
            scope = f", {view_word} « {escape(label)} »"
        else:
            scope = f", {view_word} “{escape(label)}”"
        head = localized(
            lang,
            f"<strong>Analyse de rangs inter-moteurs (CER{scope})</strong> — ",
            f"<strong>Inter-engine rank analysis (CER{scope})</strong> — ",
        )
        row = global_rank_row(result, view, _PRIMARY)
        if row is None:
            txt = localized(lang, "test non calculé.", "test not computed.")
            return f'<p class="muted">{head}{txt}</p>\n'
        policy = result.manifest.failure_policy
        clustered = clusters_declared(result)
        values = KeyMeasuresSection._macro_values(result, view, row, lang)
        if row.p is None:
            reason = escape(rank_absence_text(row, lang, policy, clustered=clustered))
            txt = localized(
                lang, f"test non calculé : {reason}.", f"test not computed: {reason}."
            )
            return f'<p class="muted">{head}{txt}{values}</p>\n'
        k = len(row.pipelines)
        between = localized(
            lang,
            "entre les deux moteurs" if k == 2 else f"entre les {k} moteurs",
            "between the two engines" if k == 2 else f"between the {k} engines",
        )
        support = support_label(row.n_documents, policy, lang, clustered=clustered)
        status = exploratory_label(lang)
        txt = localized(
            lang,
            f"{escape(omnibus_label(row, lang))} : p = {p_text(row.p, lang)} "
            f"({status} : analyse de rangs, non corrigée) {between} "
            f"({support}).",
            f"{escape(omnibus_label(row, lang))}: p = {p_text(row.p, lang)} "
            f"({status}: rank analysis, uncorrected) {between} "
            f"({support}).",
        )
        return f'<p class="muted">{head}{txt}{values}</p>\n'

    @staticmethod
    def _macro_values(
        result: RunResult, view: str, row: RankAnalysisRow, lang: str
    ) -> str:
        """Le CER **par document** de chaque moteur sur le support du test (N4, B1).

        Le tableau donne les valeurs de chaque pipeline sur son propre support, et
        son macro selon la pondération déclarée (grappes comprises) ; ce ne sont
        pas celles que le test a comparées. La valeur suit l'**estimande** du test :
        l'analyse de rangs compare des taux **par document**, sur D^M (les
        observations à référence non vide) — la valeur écrite est donc la moyenne
        par document sur D^M, **quelle que soit** la pondération des grappes, avec
        sa taille, et non le micro de D^μ. Lu du support global publié
        (``ComparisonPayload``), jamais recalculé ici."""
        support = global_support(result, view, _PRIMARY)
        if support is None or not support.macro_documents:
            return ""  # sans macro (support non défini), ou D^M défini mais vide
        clustered = clusters_declared(result)
        values = support.macro if clustered else support.document_macro
        names = (*support.ranking, *sorted(set(values) - set(support.ranking)))
        shown = " · ".join(
            f"{escape(name)} "
            + (
                "—"
                if values.get(name) is None
                else localize_decimal(f"{values[name]:.4f}", lang)
            )
            for name in names
        )
        policy = result.manifest.failure_policy
        n = len(support.macro_documents)
        scope = (
            localized(lang, "sur ces observations", "over these observations")
            if clustered or n == row.n_documents
            else localized(
                lang,
                f"sur le support commun ({support_label(n, policy, lang)})",
                f"over the common support ({support_label(n, policy, lang)})",
            )
        )
        unit = test_unit_label(result, lang)
        return localized(
            lang,
            f" CER macro — {unit} — de chaque moteur {scope} : {shown}.",
            f" Each engine's macro CER — {unit} — {scope}: {shown}.",
        )


def principal_hypotheses(
    result: RunResult,
    view: str,
    order: dict[str, int],
    lang: str,
    label: str | None = None,
) -> str:
    """Les hypothèses de la **famille principale** déclarées sur cette vue, telles
    que le payload les publie : Δ = A − B, p, p corrigée de Holm, IC, unités
    (à différence non nulle) et n₀ requis. Sans déclaration, la phrase qui le
    dit : aucune inférence confirmatoire n'est publiée, le Δ ponctuel reste au
    tableau."""
    scope = "" if label is None else f" ({escape(label)})"
    head = localized(
        lang,
        f"<strong>Hypothèse principale{scope}</strong> — ",
        f"<strong>Main hypothesis{scope}</strong> — ",
    )
    rows = [
        row
        for row_view, row in paired_rows(result)
        if row_view == view and row.family == "primary"
    ]
    if not rows:
        txt = localized(
            lang,
            "aucune hypothèse principale déclarée sur cette vue : aucune "
            "inférence confirmatoire (voir la section d'inférence pour les "
            "analyses de rangs).",
            "no main hypothesis declared on this view: no confirmatory "
            "inference (see the inference section for the rank analyses).",
        )
        return f'<p class="muted">{head}{txt}</p>\n'
    n0: dict[str, int] = {f.role: f.n0_required for f in families(result)}
    lines = "".join(
        f"<li>{_hypothesis_line(row, n0, order, lang)}</li>" for row in rows
    )
    return (
        f'<p class="muted">{head}</p>\n<ul class="muted">{lines}</ul>\n'
        + independence_note(result, lang)
    )


def _hypothesis_line(
    row: PairedInferenceRow, n0: Mapping[str, int], order: dict[str, int], lang: str
) -> str:
    a, b = row.pair
    pair = f"{engine_cell(a, order.get(a, 0))} − {engine_cell(b, order.get(b, 0))}"
    required = n0.get(row.family or "primary", 0)
    family = role_label(row.family or "primary", lang)
    if row.status == "not_estimable":
        return localized(
            lang,
            f"{pair}, {escape(row.metric)} {row.estimand} : Δ = "
            f"{delta_text(row.delta, lang)} — non estimable "
            f"({escape(reason_text(row.reason, lang))}).",
            f"{pair}, {escape(row.metric)} {row.estimand}: Δ = "
            f"{delta_text(row.delta, lang)} — not estimable "
            f"({escape(reason_text(row.reason, lang))}).",
        )
    units = localized(
        lang,
        f"{row.n_units} unités, {row.n_nonzero} à différence non nulle, n₀ requis "
        f"{required}",
        f"{row.n_units} units, {row.n_nonzero} with a nonzero difference, "
        f"required n₀ {required}",
    )
    return localized(
        lang,
        f"{pair}, {escape(row.metric)} {row.estimand} : Δ = "
        f"{delta_text(row.delta, lang)} ; p = {p_text(row.p, lang)}, corrigée de "
        f"Holm (famille {family}) : {p_text(row.p_holm, lang)} ; IC 95 % "
        f"{interval_text(row, lang)} ({units}) — {status_label(row, lang)}.",
        f"{pair}, {escape(row.metric)} {row.estimand}: Δ = "
        f"{delta_text(row.delta, lang)}; p = {p_text(row.p, lang)}, Holm-corrected "
        f"({family} family): {p_text(row.p_holm, lang)}; 95% CI "
        f"{interval_text(row, lang)} ({units}) — {status_label(row, lang)}.",
    )


def _mean(values: tuple[float, ...], lang: str) -> str:
    return localize_decimal(f"{sum(values) / len(values):.1f}", lang)


def _duration_note(durations: dict[str, Durations], lang: str) -> str:
    """Ce que ce run a mesuré, séparé de ce qu'il a relu du cache (D10).

    Une unité reprise (``--resume-dir``) garde la durée de sa première
    exécution — 114,6 s mesurées sous contention donnaient « 244,6 pages/h »
    au pilote (D-281). Le ``RunResult`` dit lesquelles (``resumed``) : leur
    cellule est marquée ↺, et la note donne, par pipeline, les deux moyennes.
    """
    split = {name: d for name, d in sorted(durations.items()) if d.resumed}
    if not split:
        return ""
    if not any(d.measured for d in durations.values()):
        head = localized(
            lang,
            "Durées ↺ : toutes les unités sont relues du cache — aucune durée "
            "n'est mesurée par ce run ; chacune est celle de la première "
            "exécution de son unité.",
            "Durations ↺: every unit is read from the cache — no duration is "
            "measured by this run; each is its unit's first-execution duration.",
        )
        return f'<p class="muted">{head}</p>\n'
    parts = []
    for name, d in split.items():
        measured = (
            localized(
                lang,
                f"{len(d.measured)} mesurée(s) par ce run "
                f"({_mean(d.measured, lang)} s/page)",
                f"{len(d.measured)} measured by this run "
                f"({_mean(d.measured, lang)} s/page)",
            )
            if d.measured
            else localized(lang, "aucune mesurée par ce run", "none measured")
        )
        inherited = localized(
            lang,
            f"{len(d.resumed)} reprise(s) du cache "
            f"({_mean(d.resumed, lang)} s/page, durée de leur première exécution)",
            f"{len(d.resumed)} resumed from the cache "
            f"({_mean(d.resumed, lang)} s/page, first-execution duration)",
        )
        parts.append(f"{escape(name)} — {measured} · {inherited}")
    head = localized(
        lang,
        "Durées ↺ : une unité reprise du cache garde la durée de sa "
        "première exécution, pas une mesure de ce run. Séparées :",
        "Durations ↺: a unit resumed from the cache keeps its "
        "first-execution duration, not a measurement of this run. Split:",
    )
    return f'<p class="muted">{head} ' + " ; ".join(parts) + ".</p>\n"


__all__ = [
    "Durations",
    "KeyMeasuresSection",
    "established_label",
    "principal_hypotheses",
    "seconds_per_page",
]
