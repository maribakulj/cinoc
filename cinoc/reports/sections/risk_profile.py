"""Section profil de risque : les fautes propres aux chaînes qui lisent l'image
comme un texte, pour 10 000 caractères de la vérité terrain (couche 7, K5b).

Lit le payload ``error_shares`` (aucun calcul de plus) : par chaîne, le nombre
d'occurrences de six types — mot remplacé par un autre mot réel, chiffre faux,
orthographe modernisée ou archaïsée, passage perdu, passage ajouté, texte remplacé —
ramené à 10 000 caractères de la vérité terrain, et le nombre de documents dont la
sortie est **tronquée** (moins de ``truncation_threshold`` fois la référence). Une
chaîne de référence déclarée (``EvaluationSpec.risk_profile``) sert de repère : le
rapport de chaque taux au sien. Un modèle qui réécrit fait peu de fautes de lettres
et beaucoup de ces six-là ; un CER proche ne le dit pas.
"""

from __future__ import annotations

from cinoc.evaluation.analysis import ErrorSharesPayload, PipelineErrorShares
from cinoc.evaluation.result import RunResult
from cinoc.reports._numbers import fmt
from cinoc.reports.engine_badges import engine_cell, engine_order
from cinoc.reports.html import escape, localized
from cinoc.reports.section import Html, SectionContext
from cinoc.reports.sections._payload import render_payload_section
from cinoc.reports.sections.error_shares import excluded_note

#: Les types lus, dans l'ordre des colonnes : ``(type, libellé FR, libellé EN)``.
RISK_TYPES = (
    ("replaced_word", "mot remplacé", "word replaced"),
    ("digit", "chiffre faux", "wrong digit"),
    ("old_spelling", "orthographe", "spelling"),
    ("passage_lost", "passage perdu", "passage lost"),
    ("passage_added", "passage ajouté", "passage added"),
    ("text_replaced", "texte remplacé", "text replaced"),
)
#: Caractères de la vérité terrain auxquels les taux sont ramenés.
PER = 10_000


def _rate(pipeline: PipelineErrorShares, error_type: str) -> float | None:
    """Occurrences du type pour 10 000 caractères de la vérité terrain."""
    if not pipeline.reference_length:
        return None
    found = sum(c.occurrences for c in pipeline.types if c.error_type == error_type)
    return PER * found / pipeline.reference_length


def _cell(rate: float | None, reference: float | None, lang: str) -> str:
    if rate is None:
        return '<td class="num-cell muted">—</td>'
    against = ""
    if reference is not None:
        text = (
            f"×{fmt(rate / reference, lang, '.1f')}"
            if reference
            else localized(lang, "réf. 0", "ref. 0")
        )
        against = f' <span class="muted">({text})</span>' if rate else ""
    shown = fmt(rate, lang, ".1f")
    return f'<td class="num-cell" data-sort="{rate:.6f}">{shown}{against}</td>'


def _block(view: str, payload: ErrorSharesPayload, lang: str) -> str:
    if payload.excluded is not None:
        return excluded_note(view, payload, lang)
    pipelines = sorted(
        payload.pipelines, key=lambda p: p.pipeline != payload.reference_pipeline
    )
    order = engine_order(p.pipeline for p in payload.pipelines)
    reference = next(
        (p for p in pipelines if p.pipeline == payload.reference_pipeline), None
    )
    head = (
        f"<th>{localized(lang, 'Chaîne', 'Pipeline')}</th>"
        + "".join(
            f'<th class="num-cell">{localized(lang, fr, en)}</th>'
            for _, fr, en in RISK_TYPES
        )
        + '<th class="num-cell">'
        + localized(lang, "Sorties tronquées", "Truncated outputs")
        + "</th>"
    )
    rows = []
    for p in pipelines:
        is_reference = reference is not None and p is reference
        cells = "".join(
            _cell(
                _rate(p, kind),
                None if reference is None or is_reference else _rate(reference, kind),
                lang,
            )
            for kind, _, _ in RISK_TYPES
        )
        mark = (
            f' <span class="muted">({localized(lang, "référence", "reference")})</span>'
            if is_reference
            else ""
        )
        flagged = " flagged" if p.truncated_documents else ""
        rows.append(
            f'<tr><td class="eng-cell">{engine_cell(p.pipeline, order[p.pipeline])}'
            f"{mark}</td>{cells}"
            f'<td class="num-cell{flagged}">{p.truncated_documents} '
            f'<span class="muted">/ {p.documents}</span></td></tr>'
        )
    share = fmt(100 * payload.truncation_threshold, lang, ".0f")
    intro = localized(
        lang,
        "<p>Les fautes que fait surtout un modèle qui <strong>lit l'image comme "
        "un texte</strong> : mot remplacé par un autre mot réel, chiffre faux, "
        "orthographe modernisée ou archaïsée, passage perdu, passage ajouté, texte "
        "remplacé. Cellule : occurrences pour 10 000 caractères de la vérité "
        "terrain"
        + (
            f" ; entre parenthèses, le rapport à la chaîne de référence "
            f"({escape(reference.pipeline)})"
            if reference is not None
            else ""
        )
        + f". « Sorties tronquées » : documents dont la sortie compte moins de "
        f"{share} % des caractères de la vérité terrain, sur le nombre de "
        "documents.</p>",
        "<p>The mistakes a model that <strong>reads the image as text</strong> "
        "mostly makes: a word replaced by another real word, a wrong digit, "
        "modernised or archaised spelling, a lost passage, an added passage, "
        "replaced text. Cell: occurrences per 10,000 ground-truth characters"
        + (
            f"; in brackets, the ratio to the reference pipeline "
            f"({escape(reference.pipeline)})"
            if reference is not None
            else ""
        )
        + f". “Truncated outputs”: documents whose output has fewer than {share}% "
        "of the ground-truth characters, out of the number of documents.</p>",
    )
    note = localized(
        lang,
        "Les effectifs sont petits : un taux se lit avec ses occurrences "
        "(<em>Ce que pèsent les conventions dans le taux</em>). Un bloc d'éditions "
        "contigu est une occurrence.",
        "Counts are small: read a rate with its occurrences (<em>What conventions "
        "weigh in the rate</em>). A contiguous block of edits is one occurrence.",
    )
    return (
        f"<h3>{view}{escape(payload.metric)}</h3>\n{intro}"
        '<table class="data">\n<thead><tr>'
        f"{head}</tr></thead>\n<tbody>{''.join(rows)}</tbody>\n</table>\n"
        f'<p class="muted">{note}</p>\n'
    )


class RiskProfileSection:
    """Les six types propres aux modèles qui réécrivent, pour 10 000 caractères, et
    les sorties tronquées (lecture seule du payload ``error_shares``)."""

    name = "risk_profile"
    requires: tuple[str, ...] = ()

    def render(self, result: RunResult, ctx: SectionContext) -> Html | None:
        return render_payload_section(
            result,
            ctx,
            payload_type=ErrorSharesPayload,
            title=localized(ctx.lang, "Profil de risque", "Risk profile"),
            block=lambda view, payload: _block(view, payload, ctx.lang),
        )


__all__ = ["PER", "RISK_TYPES", "RiskProfileSection"]
