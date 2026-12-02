"""Tableaux de l'inférence : lignes appariées, familles, analyses de rangs (couche 7).

Lecture **seule** des payloads ``paired_inference`` et ``rank_analyses`` : « publié »
veut dire affiché. Le Δ ponctuel est toujours écrit ; la p, la p corrigée de Holm
et l'IC ne le sont que si le payload les porte (SF, famille déclarée). Aucune
colonne « résultat » : le statut dit sous quelle déclaration la ligne a été
obtenue (``confirmatoire`` / ``exploratoire`` / ``non estimable``), jamais un
verdict.
"""

from __future__ import annotations

from collections.abc import Mapping

from cinoc.evaluation.inference_payloads import (
    PairedInferenceRow,
    RankAnalysesPayload,
    RankAnalysisRow,
)
from cinoc.evaluation.result import RunResult
from cinoc.reports._numbers import localize_decimal
from cinoc.reports.engine_badges import engine_cell
from cinoc.reports.html import escape, localized, view_label
from cinoc.reports.sections._inference_text import (
    clusters_declared,
    delta_text,
    effective_label,
    families,
    family_sentence,
    global_rank_row,
    interval_text,
    omnibus_label,
    p_text,
    paired_rows,
    rank_absence_text,
    rank_reason_text,
    reason_text,
    status_label,
    test_unit_label,
)
from cinoc.reports.sections._tables import global_support


def _th(label: str, numeric: bool) -> str:
    return f'<th class="num-cell">{label}</th>' if numeric else f"<th>{label}</th>"


def _pair_cell(row: PairedInferenceRow, order: Mapping[str, int]) -> str:
    a, b = row.pair
    return f"{engine_cell(a, order.get(a, 0))} − {engine_cell(b, order.get(b, 0))}"


def _units_cell(row: PairedInferenceRow, lang: str) -> str:
    unit = localized(
        lang,
        "grappes" if row.unit == "cluster" else "documents",
        "clusters" if row.unit == "cluster" else "documents",
    )
    draws = ""
    if row.n_draws is not None:
        draws = localized(
            lang,
            f' <span class="muted">(tirages : {row.n_draws}, graine {row.seed})</span>',
            f' <span class="muted">(draws: {row.n_draws}, seed {row.seed})</span>',
        )
    nonzero = "—" if row.n_nonzero is None else str(row.n_nonzero)
    return f"{row.n_units} {unit} ({nonzero}){draws}"


def _paired_table(
    rows: list[PairedInferenceRow], order: Mapping[str, int], lang: str
) -> str:
    head = "".join(
        _th(label, numeric)
        for label, numeric in (
            (localized(lang, "Métrique", "Metric"), False),
            (localized(lang, "Estimande", "Estimand"), False),
            ("A − B", False),
            ("Δ", True),
            (localized(lang, "p (SF)", "p (SF)"), True),
            (localized(lang, "p (Holm)", "p (Holm)"), True),
            (localized(lang, "IC 95 % (inversion)", "95% CI (inversion)"), True),
            (localized(lang, "Unités (non nulles)", "Units (nonzero)"), True),
            (localized(lang, "n eff. réf.", "ref. eff. n"), True),
            (localized(lang, "Statut", "Status"), False),
        )
    )
    body = []
    for row in rows:
        reason = (
            f' <span class="muted">({escape(reason_text(row.reason, lang))})</span>'
            if row.reason is not None
            else ""
        )
        eff = (
            "—"
            if row.n_eff_ref is None
            else localize_decimal(f"{row.n_eff_ref:.1f}", lang)
        )
        body.append(
            f'<tr><td class="eng-cell">{escape(row.metric)}</td>'
            f"<td>{row.estimand}</td>"
            f"<td>{_pair_cell(row, order)}</td>"
            f'<td class="disp">{delta_text(row.delta, lang)}</td>'
            f'<td class="disp">{p_text(row.p, lang)}</td>'
            f'<td class="disp">{p_text(row.p_holm, lang)}</td>'
            f'<td class="disp">{interval_text(row, lang)}</td>'
            f'<td class="disp">{_units_cell(row, lang)}</td>'
            f'<td class="disp">{eff}</td>'
            f"<td>{status_label(row, lang)}{reason}</td></tr>"
        )
    return (
        f'<table class="data">\n<thead><tr>{head}</tr></thead>\n'
        f"<tbody>{''.join(body)}</tbody>\n</table>\n"
    )


def paired_inference_html(
    result: RunResult, order: Mapping[str, int], lang: str
) -> str:
    """Les lignes **déclarées** de chaque vue, les familles et leur n₀, puis, repliées,
    les lignes **exploratoires** (hors famille, p non corrigée)."""
    by_view: dict[str, list[PairedInferenceRow]] = {}
    for view, row in paired_rows(result):
        by_view.setdefault(view, []).append(row)
    if not by_view:
        return ""
    multi = len({a.view for a in result.analyses}) > 1
    blocks = []
    for family in families(result):
        blocks.append(f'<p class="muted">{family_sentence(result, family, lang)}</p>\n')
    if not families(result):
        blocks.append(
            '<p class="muted">'
            + localized(
                lang,
                "Aucune hypothèse déclarée par la spec : aucune inférence "
                "confirmatoire, aucune p corrigée (le Δ ponctuel reste publié). "
                "Les lignes ci-dessous sont exploratoires.",
                "No hypothesis declared by the spec: no confirmatory inference, "
                "no corrected p (the point Δ is still published). The rows below "
                "are exploratory.",
            )
            + "</p>\n"
        )
    for view, rows in by_view.items():
        head = f"<h3>{escape(view_label(view, lang))}</h3>\n" if multi else ""
        declared = [r for r in rows if r.family is not None]
        exploratory = [r for r in rows if r.family is None]
        block = head
        if declared:
            block += _paired_table(declared, order, lang)
        if exploratory:
            summary = localized(
                lang,
                f"Comparaisons exploratoires, hors famille ({len(exploratory)})",
                f"Exploratory comparisons, outside the family ({len(exploratory)})",
            )
            block += (
                f"<details><summary>{summary}</summary>\n"
                + _paired_table(exploratory, order, lang)
                + "</details>\n"
            )
        blocks.append(block)
    return "".join(blocks)


def _rank_table(
    rows: list[RankAnalysisRow], order: Mapping[str, int], lang: str
) -> str:
    th = [
        (localized(lang, "Métrique", "Metric"), False),
        (localized(lang, "Analyse", "Analysis"), False),
        (localized(lang, "Pipelines", "Pipelines"), False),
        ("n", True),
        (localized(lang, "non nulles", "non-zero"), True),
        ("p", True),
        (localized(lang, "Remarque", "Note"), False),
    ]
    head = "".join(_th(label, numeric) for label, numeric in th)
    body = []
    for row in rows:
        names = " · ".join(
            engine_cell(name, order.get(name, 0)) for name in row.pipelines
        )
        note = (
            f"{escape(rank_reason_text(row.reason, lang))}"
            if row.reason is not None
            else (
                localized(
                    lang,
                    f"permutation tirée ({row.n_draws} tirages, graine {row.seed})",
                    f"sampled permutation ({row.n_draws} draws, seed {row.seed})",
                )
                if row.n_draws is not None
                else localized(lang, "permutation exacte", "exact permutation")
            )
        )
        nonzero = "—" if row.n_nonzero is None else str(row.n_nonzero)
        body.append(
            f'<tr><td class="eng-cell">{escape(row.metric)}</td>'
            f"<td>{row.test.capitalize()}</td><td>{names}</td>"
            f'<td class="disp">{row.n_documents}</td>'
            f'<td class="disp">{nonzero}</td>'
            f'<td class="disp">{p_text(row.p, lang)}</td><td>{note}</td></tr>'
        )
    return (
        f'<table class="data">\n<thead><tr>{head}</tr></thead>\n'
        f"<tbody>{''.join(body)}</tbody>\n</table>\n"
    )


def _nemenyi_text(row: RankAnalysisRow, lang: str) -> str:
    if not row.pairwise:
        return ""
    pairs = " · ".join(
        f"{escape(p.a)} − {escape(p.b)} : {p_text(p.p, lang)}" for p in row.pairwise
    )
    ranks = " · ".join(
        f"{escape(r.pipeline)} {localize_decimal(f'{r.mean_rank:.3f}', lang)}"
        for r in row.mean_ranks
    )
    return localized(
        lang,
        f'<p class="muted">{escape(row.metric)} — rangs moyens : {ranks}. Nemenyi '
        f"(loi de permutation du plus grand écart de rangs), p par paire : "
        f"{pairs}.</p>\n",
        f'<p class="muted">{escape(row.metric)} — mean ranks: {ranks}. Nemenyi '
        f"(permutation law of the largest rank gap), p per pair: {pairs}.</p>\n",
    )


def _rank_block(
    result: RunResult,
    view_prefix: str,
    view: str,
    row: RankAnalysisRow,
    order: Mapping[str, int],
    lang: str,
) -> str:
    """Les rangs de l'analyse **globale** d'une métrique : rang moyen de chaque
    pipeline et, à côté, la valeur de l'**estimande du test** : la moyenne **par
    document** sur D^M quand l'unité est le document, le macro **par grappe** (selon
    la pondération déclarée) quand le corpus déclare des grappes — avec sa taille.
    Lue du support global publié (``ComparisonPayload``), jamais recalculée ici."""
    support = global_support(result, view, row.metric)
    clustered = clusters_declared(result)
    # Unité = grappe : le macro publié (pondération déclarée) ; sinon le document.
    macros = (
        {}
        if support is None
        else support.macro if clustered else support.document_macro
    )
    # ``macro_documents is None`` : métrique sans macro (≠ ``()``, D^M vide).
    documents = None if support is None else support.macro_documents
    size = (
        ""
        if documents is None
        else ", "
        + effective_label(
            row.n_documents if clustered else len(documents), lang, clustered=clustered
        )
    )
    body = []
    for rank in sorted(row.mean_ranks, key=lambda r: (r.mean_rank, r.pipeline)):
        macro = macros.get(rank.pipeline)
        cell = (
            '<td class="disp muted">—</td>'
            if macro is None
            else f'<td class="disp">{localize_decimal(f"{macro:.4f}", lang)}</td>'
        )
        body.append(
            f'<tr><td class="eng-cell">'
            f"{engine_cell(rank.pipeline, order.get(rank.pipeline, 0))}</td>"
            f'<td class="disp">{localize_decimal(f"{rank.mean_rank:.3f}", lang)}</td>'
            f"{cell}</tr>"
        )
    policy = result.manifest.failure_policy
    note = (
        escape(rank_absence_text(row, lang, policy, clustered=clustered))
        if row.p is None
        else escape(omnibus_label(row, lang))
    )
    # Le titre nomme l'unité sous grappes ; sans grappe il garde « n=… » seul.
    title_size = (
        effective_label(row.n_documents, lang, clustered=True)
        if clustered
        else f"n={row.n_documents}"
    )
    head = localized(
        lang,
        f"<h3>{view_prefix}{escape(row.metric)} — rangs ({title_size})</h3>\n",
        f"<h3>{view_prefix}{escape(row.metric)} — ranks ({title_size})</h3>\n",
    )
    unit = test_unit_label(result, lang)
    th_macro = localized(
        lang,
        f"{escape(row.metric)} macro — {unit}{size}",
        f"macro {escape(row.metric)} — {unit}{size}",
    )
    return (
        head
        + f'<p class="muted">{note}</p>\n'
        + '<table class="data">\n<thead><tr><th>Pipeline</th>'
        + f'<th class="num-cell">{localized(lang, "rang moyen", "mean rank")}</th>'
        + f'<th class="num-cell">{th_macro}</th></tr></thead>\n'
        + f"<tbody>{''.join(body)}</tbody>\n</table>\n"
    )


def rank_analyses_html(
    result: RunResult, order: Mapping[str, int], lang: str
) -> str:
    """Les analyses de rangs par document (Wilcoxon, Friedman, Nemenyi)."""
    multi = len({a.view for a in result.analyses}) > 1
    blocks = []
    for analysis in result.analyses:
        payload = analysis.payload
        if not isinstance(payload, RankAnalysesPayload) or not payload.rows:
            continue
        head = (
            f"<h3>{escape(view_label(analysis.view, lang))}</h3>\n" if multi else ""
        )
        rows = list(payload.rows)
        prefix = (
            f"{escape(view_label(analysis.view, lang))} · " if multi else ""
        )
        globals_ = [
            global_rank_row(result, analysis.view, metric)
            for metric in dict.fromkeys(r.metric for r in rows)
        ]
        blocks.append(
            head
            + "".join(
                _rank_block(result, prefix, analysis.view, g, order, lang)
                for g in globals_
                if g is not None and g.mean_ranks
            )
            + _rank_table(rows, order, lang)
            + "".join(_nemenyi_text(row, lang) for row in rows)
        )
    if not blocks:
        return ""
    title = localized(
        lang, "Analyses de rangs par document", "Per-document rank analyses"
    )
    prose = localized(
        lang,
        '<p class="muted">Wilcoxon signé-rangs par paire (documents de D^M '
        "communs aux deux), Friedman et Nemenyi à partir de trois pipelines "
        "(documents communs à tous) : la p est une loi de permutation exacte "
        "(tirée au-delà de 2<sup>16</sup>), jamais l'approximation du χ². Les "
        "rangs comparent des taux <b>par document</b> : ce n'est pas le test du "
        "micro ni celui du macro.</p>\n",
        '<p class="muted">Wilcoxon signed-rank per pair (D^M documents common to '
        "both), Friedman and Nemenyi from three pipelines (documents common to "
        "all): the p is an exact permutation law (sampled beyond 2<sup>16</sup>), "
        "never the χ² approximation. Ranks compare <b>per-document</b> rates: "
        "this is neither the micro test nor the macro one.</p>\n",
    )
    return f"<h3>{title}</h3>\n{prose}" + "".join(blocks)


def paired_prose(lang: str) -> str:
    """Ce que dit la section de ses lignes appariées (la procédure, une fois)."""
    return localized(
        lang,
        '<p class="muted">Chaque ligne compare deux pipelines (Δ = A − B) sur leur '
        "support apparié. <b>Changement de signe exact</b> (SF) : A et B sont "
        "échangés dans chaque unité (document, ou grappe déclarée), p énumérée "
        "jusqu'à 2<sup>16</sup> échanges, tirée au-delà ; l'IC est l'inversion du "
        "même test, sous un effet constant. Seules les hypothèses "
        "<b>déclarées avant l'expérience</b> par la spec sont corrigées (Holm, par "
        "famille) ; toute autre ligne est exploratoire (p brute). Un Δ micro dont "
        "le dénominateur dépend de la sortie (exactitudes, F1, MER) n'est pas "
        "estimable : son Δ ponctuel est publié seul. Aucun IC n'est publié par "
        "moteur.</p>\n",
        '<p class="muted">Each row compares two pipelines (Δ = A − B) over their '
        "paired support. <b>Exact sign flip</b> (SF): A and B are exchanged "
        "within each unit (document, or declared cluster), the p is enumerated up "
        "to 2<sup>16</sup> exchanges, sampled beyond; the CI is the inversion of "
        "the same test, under a constant effect. Only the hypotheses "
        "<b>declared before the experiment</b> by the spec are corrected (Holm, "
        "per family); every other row is exploratory (raw p). A micro Δ whose "
        "denominator depends on the output (accuracies, F1, MER) is not "
        "estimable: its point Δ is published alone. No per-engine CI is "
        "published.</p>\n",
    )


__all__ = ["paired_inference_html", "paired_prose", "rank_analyses_html"]
