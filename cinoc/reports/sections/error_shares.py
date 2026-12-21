"""Section parts d'erreurs : ce que pèsent les conventions dans le taux (couche 7).

Lit le payload ``error_shares`` : pour chaque chaîne, ses éditions rangées par type
d'erreur, et par nature (convention d'écriture, défaut de la vérité terrain, lecture
fausse). Les parts **somment, à l'unité, au taux** (éditions sur longueur de la
vérité terrain, micro) ; le taux **sans les conventions** retire les éditions de
nature ``convention`` — le calcul de ``cinoc errors rates --without-nature
convention``, sans index. Placée après les mesures clés : c'est le chiffre qui dit
si un écart de CER est une lecture ou une écriture.

Une lecture **exploratoire**, dite comme telle : sous un profil qui replierait ces
différences, l'alignement changerait, et le taux avec lui. Aucun scalaire de
classement ; aucun chiffre n'est recalculé ici que le quotient de deux entiers du
payload.
"""

from __future__ import annotations

from collections.abc import Mapping

from cinoc.evaluation.analysis import ErrorSharesPayload, PipelineErrorShares
from cinoc.evaluation.result import RunResult
from cinoc.reports._numbers import fmt_pct
from cinoc.reports.engine_badges import engine_cell, engine_order
from cinoc.reports.html import escape, localized
from cinoc.reports.section import Html, SectionContext
from cinoc.reports.sections._payload import render_payload_section

#: Les trois natures, dans l'ordre de lecture, avec leur libellé.
_NATURES = (
    ("convention", "convention d'écriture", "writing convention"),
    ("truth", "défaut de la vérité terrain", "ground-truth defect"),
    ("error", "lecture fausse", "misreading"),
)


def _edits_of(
    pipeline: PipelineErrorShares, natures: Mapping[str, str], nature: str
) -> int:
    return sum(c.edits for c in pipeline.types if natures[c.error_type] == nature)


def _share(edits: int, length: int, lang: str) -> str:
    """Éditions sur longueur de la vérité terrain, en pourcentage ; « — » sans
    vérité terrain."""
    return fmt_pct(edits / length, lang, decimals=2) if length else "—"


def _missing(pipeline: PipelineErrorShares, lang: str) -> str:
    """Les unités sans texte noté, hors de ces parts (voir le payload)."""
    if not pipeline.missing_documents:
        return ""
    title = localized(
        lang,
        "unités notées comme une page vide : hors de ces parts",
        "units scored as an empty page: outside these shares",
    )
    return f' <span class="muted" title="{title}">+{pipeline.missing_documents}</span>'


def _summary(payload: ErrorSharesPayload, lang: str) -> str:
    natures = {t.error_type: t.nature for t in payload.types}
    order = engine_order(p.pipeline for p in payload.pipelines)
    head = (
        f"<th>{localized(lang, 'Chaîne', 'Pipeline')}</th>"
        f'<th class="num-cell">{localized(lang, "Documents", "Documents")}</th>'
        f'<th class="num-cell">{localized(lang, "Taux", "Rate")}</th>'
        + "".join(
            f'<th class="num-cell">{localized(lang, fr, en)}</th>'
            for _, fr, en in _NATURES
        )
        + f'<th class="num-cell">'
        f"{localized(lang, 'Taux sans les conventions', 'Rate without conventions')}"
        "</th>"
    )
    rows = []
    for p in payload.pipelines:
        kept = p.edits - _edits_of(p, natures, "convention")
        cells = "".join(
            '<td class="num-cell">'
            + _share(_edits_of(p, natures, n), p.reference_length, lang)
            + "</td>"
            for n, _, _ in _NATURES
        )
        rows.append(
            '<tr><td class="eng-cell">'
            f"{engine_cell(p.pipeline, order[p.pipeline])}</td>"
            f'<td class="num-cell">{p.documents}{_missing(p, lang)}</td>'
            f'<td class="num-cell">{_share(p.edits, p.reference_length, lang)}</td>'
            f"{cells}"
            f'<td class="num-cell"><strong>'
            f"{_share(kept, p.reference_length, lang)}</strong></td></tr>"
        )
    return (
        '<table class="data">\n<thead><tr>'
        f"{head}</tr></thead>\n<tbody>{''.join(rows)}</tbody>\n</table>\n"
    )


def _by_type(payload: ErrorSharesPayload, lang: str) -> str:
    order = engine_order(p.pipeline for p in payload.pipelines)
    total = {
        t.error_type: sum(
            c.edits
            for p in payload.pipelines
            for c in p.types
            if c.error_type == t.error_type
        )
        for t in payload.types
    }
    infos = sorted(payload.types, key=lambda t: (-total[t.error_type], t.error_type))
    nature_label = {n: localized(lang, fr, en) for n, fr, en in _NATURES}
    head = (
        f"<th>{localized(lang, 'Type', 'Type')}</th>"
        f"<th>{localized(lang, 'Nature', 'Nature')}</th>"
        + "".join(
            f'<th class="num-cell">{engine_cell(p.pipeline, order[p.pipeline])}</th>'
            for p in payload.pipelines
        )
    )
    rows = []
    for info in infos:
        cells = []
        for p in payload.pipelines:
            found = next((c for c in p.types if c.error_type == info.error_type), None)
            if found is None:
                cells.append('<td class="num-cell muted">—</td>')
                continue
            share = _share(found.edits, p.reference_length, lang)
            cells.append(
                f'<td class="num-cell">{share} '
                f'<span class="muted">({found.occurrences})</span></td>'
            )
        label = info.label_en if lang == "en" else info.label_fr
        css = ' class="muted"' if info.nature != "error" else ""
        rows.append(
            f"<tr{css}><td>{escape(label)} <code>{escape(info.error_type)}</code></td>"
            f"<td>{nature_label[info.nature]}</td>{''.join(cells)}</tr>"
        )
    return (
        '<table class="data">\n<thead><tr>'
        f"{head}</tr></thead>\n<tbody>{''.join(rows)}</tbody>\n</table>\n"
    )


def excluded_note(view: str, payload: ErrorSharesPayload, lang: str) -> str:
    """Le bloc d'une vue exclue : la raison, au lieu d'un silence (D-455)."""
    return (
        f"<h3>{view}{escape(payload.metric)}</h3>\n<p>"
        + localized(
            lang,
            "Parts non calculées pour cette vue : elle compte les caractères en "
            "graphèmes (défaut) et un texte noté a un graphème de plusieurs points "
            "de code (lettre et marque combinante) ; les occurrences, en points de "
            "code, ne sommeraient pas aux éditions publiées. Déclarer "
            "<code>character_unit: codepoint</code> sur la vue les rétablit.",
            "Shares not computed for this view: it counts characters in graphemes "
            "(the default) and a scored text has a grapheme of several code points "
            "(a letter with a combining mark); the occurrences, in code points, "
            "would not add up to the published edits. Declaring "
            "<code>character_unit: codepoint</code> on the view restores them.",
        )
        + "</p>\n"
    )


def _block(view: str, payload: ErrorSharesPayload, lang: str) -> str:
    if payload.excluded is not None:
        return excluded_note(view, payload, lang)
    intro = localized(
        lang,
        "<p>Ce que pèse chaque nature d'erreur dans le taux de chaque chaîne : "
        "écarts d'écriture (une convention), défauts de la vérité terrain, lectures "
        "fausses. Les parts <strong>somment au taux</strong> (éditions sur nombre de "
        "caractères de la vérité terrain, tous documents confondus). « Taux sans les "
        "conventions » retire les éditions de nature <em>convention</em> : si deux "
        "chaînes s'écartent surtout par là, l'écart tient à l'écriture, non à la "
        "lecture. Lecture exploratoire, pas un score à classer : sous un profil qui "
        "replie ces différences, l'alignement changerait, et le taux avec lui.</p>",
        "<p>What each nature of error weighs in each pipeline's rate: writing "
        "differences (a convention), ground-truth defects, misreadings. The shares "
        "<strong>add up to the rate</strong> (edits over the number of ground-truth "
        "characters, all documents pooled). “Rate without conventions” removes the "
        "edits of nature <em>convention</em>: if two pipelines differ mostly there, "
        "the gap lies in the writing, not the reading. An exploratory reading, not "
        "a score to rank: under a profile that folds these differences, the "
        "alignment would change, and the rate with it.</p>",
    )
    note = localized(
        lang,
        f"Types : règles de <code>error_types.yaml</code> (empreinte "
        f"{escape(payload.types_digest[:12])}), la première qui reconnaît "
        "l'occurrence ; sinon « autre ». Un bloc d'éditions contigu est une "
        "occurrence : un mot peut en compter deux. Cellule : part du taux "
        "(occurrences).",
        f"Types: rules of <code>error_types.yaml</code> (digest "
        f"{escape(payload.types_digest[:12])}), the first that recognises the "
        "occurrence; otherwise “other”. A contiguous block of edits is one "
        "occurrence: a word can count two. Cell: share of the rate (occurrences).",
    )
    return (
        f"<h3>{view}{escape(payload.metric)}</h3>\n{intro}"
        f"{_summary(payload, lang)}{_by_type(payload, lang)}"
        f'<p class="muted">{note}</p>\n'
    )


class ErrorSharesSection:
    """La part de chaque nature et de chaque type d'erreur dans le taux, et le taux
    sans les conventions (lecture seule du payload ``error_shares``)."""

    name = "error_shares"
    requires: tuple[str, ...] = ()

    def render(self, result: RunResult, ctx: SectionContext) -> Html | None:
        return render_payload_section(
            result,
            ctx,
            payload_type=ErrorSharesPayload,
            title=localized(
                ctx.lang,
                "Ce que pèsent les conventions dans le taux",
                "What conventions weigh in the rate",
            ),
            block=lambda view, payload: _block(view, payload, ctx.lang),
        )


__all__ = ["ErrorSharesSection", "excluded_note"]
