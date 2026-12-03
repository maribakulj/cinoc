"""Section inférence inter-moteurs : lignes appariées, familles, rangs (couche 7).

Lit, sans recalculer, les payloads de l'inférence conditionnelle
(``CONTRATS.md`` § 2.1 d) : ``paired_inference`` — Δ ponctuel, p de changement de
signe exact (SF), p corrigée de Holm et IC par inversion des **hypothèses déclarées**
par la spec, leurs familles (m, n₀ requis), puis, repliées, les lignes
**exploratoires** — et ``rank_analyses`` — Wilcoxon par paire, Friedman et Nemenyi
(analyses de rangs par document, distinctes des tests du micro et du macro).
Aucun verdict : chaque ligne porte son statut (``confirmatoire`` / ``exploratoire`` /
``non estimable``) et son motif.

Puis les payloads ``inter_engine`` : complémentarité oracle (borne **supérieure**
bag-of-words, documentée comme telle — anti-surinterprétation) et divergence
Jensen-Shannon des profils d'erreurs.
"""

from __future__ import annotations

from collections.abc import Mapping

from cinoc.evaluation.analysis import (
    InterEngineComplementarity,
    InterEngineDivergence,
    InterEnginePayload,
)
from cinoc.evaluation.result import RunResult
from cinoc.reports._numbers import localize_decimal
from cinoc.reports.engine_badges import engine_cell, engine_order
from cinoc.reports.html import escape, localized, view_prefix
from cinoc.reports.section import Html, SectionContext
from cinoc.reports.sections._inference_tables import (
    paired_inference_html,
    paired_prose,
    rank_analyses_html,
)
from cinoc.reports.sections._inference_text import independence_note


def _complementarity_block(
    view: str, comp: InterEngineComplementarity, order: Mapping[str, int], lang: str
) -> str:
    """Rendu du bloc complémentarité : rappel par moteur seul vs oracle."""
    rows: list[str] = []
    for item in comp.per_engine_recall:
        badge = engine_cell(item.pipeline, order.get(item.pipeline, 0))
        best = localized(
            lang,
            " (meilleur seul)" if item.pipeline == comp.best_engine else "",
            " (best single)" if item.pipeline == comp.best_engine else "",
        )
        rows.append(
            f'<tr><td class="eng-cell">{badge}{best}</td>'
            f'<td class="disp">{localize_decimal(f"{item.recall:.1%}", lang)}</td></tr>'
        )
    oracle_recall = localize_decimal(f"{comp.oracle_recall:.1%}", lang)
    rows.append(
        localized(
            lang,
            f'<tr><td class="eng-cell">oracle (union des '
            f"{len(comp.per_engine_recall)} moteurs)</td>"
            f'<td class="disp">{oracle_recall}</td></tr>',
            f'<tr><td class="eng-cell">oracle (union of '
            f"{len(comp.per_engine_recall)} engines)</td>"
            f'<td class="disp">{oracle_recall}</td></tr>',
        )
    )
    gap_documents = [d for d in comp.per_document if d.absolute_gap > 0]
    documents = ""
    if gap_documents:
        document_rows = "".join(
            f'<tr><td class="eng-cell">{escape(d.document_id)}</td>'
            f'<td class="disp">{localize_decimal(f"{d.oracle_recall:.1%}", lang)}</td>'
            f'<td class="disp">'
            f'{localize_decimal(f"{d.best_single_recall:.1%}", lang)}</td>'
            f'<td class="disp">{localize_decimal(f"{d.absolute_gap:.1%}", lang)}</td>'
            "</tr>"
            for d in gap_documents
        )
        doc_prose = localized(
            lang,
            '<p class="muted">Documents au plus fort écart oracle − meilleur '
            "(échantillon borné) :</p>\n",
            '<p class="muted">Documents with the largest oracle − best gap '
            "(bounded sample):</p>\n",
        )
        th_document = localized(lang, "Document", "Document")
        th_oracle = localized(lang, "oracle", "oracle")
        th_best_single = localized(lang, "meilleur seul", "best single")
        th_gap = localized(lang, "écart", "gap")
        documents = (
            doc_prose
            + '<table class="data">\n<thead><tr><th>'
            f"{th_document}</th>"
            f'<th class="num-cell">{th_oracle}</th>'
            f'<th class="num-cell">{th_best_single}</th>'
            f'<th class="num-cell">{th_gap}</th></tr></thead>\n'
            f"<tbody>{document_rows}</tbody>\n</table>\n"
        )
    head = localized(
        lang,
        f"<h3>{view}complémentarité des moteurs "
        f"(oracle, n={comp.n_documents} documents)</h3>\n",
        f"<h3>{view}engine complementarity "
        f"(oracle, n={comp.n_documents} documents)</h3>\n",
    )
    prose = localized(
        lang,
        '<p class="muted">Rappel des tokens de la GT (multiset) par moteur '
        "seul, contre l'<strong>oracle</strong> : l'union des moteurs où "
        "chaque token est rattrapé par le meilleur moteur sur ce token. "
        "<strong>Borne supérieure</strong> optimiste, en sac de mots — "
        "l'<strong>ordre est ignoré</strong> ; un vote séquentiel réel ferait "
        "au mieux autant, en général moins. À lire comme un plafond de gain "
        "d'ensemble, pas une prédiction.</p>\n",
        '<p class="muted">Recall of GT tokens (multiset) per single '
        "engine, against the <strong>oracle</strong>: the union of engines where "
        "each token is recovered by the best engine on that token. "
        "<strong>Upper bound</strong>, optimistic, bag-of-words — "
        "<strong>order is ignored</strong>; a real sequential vote would do "
        "at best as well, generally less. Read it as a ceiling of ensemble gain, "
        "not a prediction.</p>\n",
    )
    th_pipeline = localized(lang, "Pipeline", "Pipeline")
    th_token_recall = localized(lang, "rappel tokens", "token recall")
    abs_gap = localize_decimal(f"{comp.absolute_gap:.1%}", lang)
    rel_gap = localize_decimal(f"{comp.relative_gap:.1%}", lang)
    gap_prose = localized(
        lang,
        f'<p class="muted">Écart absolu oracle − meilleur '
        f"({escape(comp.best_engine)}) : {abs_gap} ; écart "
        f"relatif : {rel_gap} des erreurs du meilleur moteur "
        "théoriquement rattrapables par un ensemble.</p>\n",
        f'<p class="muted">Absolute oracle − best gap '
        f"({escape(comp.best_engine)}): {abs_gap} ; relative "
        f"gap: {rel_gap} of the best engine's errors "
        "theoretically recoverable by an ensemble.</p>\n",
    )
    return (
        head
        + prose
        + '<table class="data">\n<thead><tr><th>'
        f"{th_pipeline}</th>"
        f'<th class="num-cell">{th_token_recall}</th></tr></thead>\n'
        f"<tbody>{''.join(rows)}</tbody>\n</table>\n"
        + gap_prose
        + documents
    )


def _divergence_block(
    view: str, divergence: InterEngineDivergence, order: Mapping[str, int], lang: str
) -> str:
    """Rendu du bloc divergence : JS paire-à-paire sur les profils d'erreurs."""
    rows = "".join(
        f'<tr><td class="eng-cell">'
        f"{engine_cell(pair.a, order.get(pair.a, 0))} · "
        f"{engine_cell(pair.b, order.get(pair.b, 0))}</td>"
        f'<td class="disp">{localize_decimal(f"{pair.divergence:.4f}", lang)}</td></tr>'
        for pair in divergence.pairs
    )
    if divergence.max_pair is not None:
        max_div = localize_decimal(f"{divergence.max_pair.divergence:.4f}", lang)
        max_pair = localized(
            lang,
            f'<p class="muted">Paire la plus divergente : '
            f"{escape(divergence.max_pair.a)} · {escape(divergence.max_pair.b)} "
            f"({max_div} bit).</p>\n",
            f'<p class="muted">Most divergent pair: '
            f"{escape(divergence.max_pair.a)} · {escape(divergence.max_pair.b)} "
            f"({max_div} bit).</p>\n",
        )
    else:
        max_pair = localized(
            lang,
            '<p class="muted">Profils d\'erreurs identiques : aucune paire '
            "divergente.</p>\n",
            '<p class="muted">Identical error profiles: no divergent '
            "pair.</p>\n",
        )
    head = localized(
        lang,
        f"<h3>{view}divergence des profils d'erreurs "
        "(Jensen-Shannon)</h3>\n",
        f"<h3>{view}divergence of error profiles "
        "(Jensen-Shannon)</h3>\n",
    )
    prose = localized(
        lang,
        '<p class="muted">Divergence JS en bits ([0 ; 1]) entre les '
        "distributions de classes d'erreurs (taxonomie) des moteurs : 0 = "
        "mêmes natures d'erreurs, 1 = profils disjoints. Une paire divergente "
        "se trompe différemment — candidate naturelle à un ensemble.</p>\n",
        '<p class="muted">JS divergence in bits ([0 ; 1]) between the '
        "error-class distributions (taxonomy) of the engines: 0 = "
        "same kinds of errors, 1 = disjoint profiles. A divergent pair "
        "errs differently — a natural candidate for an ensemble.</p>\n",
    )
    th_pair = localized(lang, "Paire", "Pair")
    return (
        head
        + prose
        + '<table class="data">\n<thead><tr><th>'
        f"{th_pair}</th>"
        '<th class="num-cell">JS (bits)</th></tr></thead>\n'
        f"<tbody>{rows}</tbody>\n</table>\n"
        + max_pair
    )


def _inter_engine_blocks(
    result: RunResult, order: Mapping[str, int], lang: str
) -> str:
    """Blocs complémentarité + divergence de chaque payload ``inter_engine``."""
    multi = len({a.view for a in result.analyses}) > 1
    blocks: list[str] = []
    for analysis in result.analyses:
        payload = analysis.payload
        if not isinstance(payload, InterEnginePayload):
            continue
        label = view_prefix(analysis.view, lang, multi=multi)
        if payload.complementarity is not None:
            blocks.append(
                _complementarity_block(
                    label, payload.complementarity, order, lang
                )
            )
        if payload.taxonomy_divergence is not None:
            blocks.append(
                _divergence_block(
                    label, payload.taxonomy_divergence, order, lang
                )
            )
    return "".join(blocks)


class CrossEngineSection:
    """Inférence appariée (SF, Holm par famille), analyses de rangs, recouvrement."""

    name = "cross_engine"
    requires: tuple[str, ...] = ()

    def render(self, result: RunResult, ctx: SectionContext) -> Html | None:
        lang = ctx.lang
        order = engine_order(p.pipeline for p in result.pipelines)
        inter_engine = _inter_engine_blocks(result, order, lang)
        paired = paired_inference_html(result, order, lang)
        ranks = rank_analyses_html(result, order, lang)
        if not paired and not ranks and not inter_engine:
            return None
        title = localized(
            lang,
            "Inférence appariée et analyses de rangs",
            "Paired inference and rank analyses",
        )
        prose = paired_prose(lang) if paired else ""
        unit = independence_note(result, lang)
        return Html(
            f"<h2>{title}</h2>\n" + prose + unit + paired + ranks + inter_engine
        )


__all__ = ["CrossEngineSection"]
