"""Section écarts systématiques : l'inventaire des signes, avant les scores (couche 7).

Lit le payload ``sign_inventory`` : les signes que la vérité terrain et une sortie
n'écrivent pas pareil, **à sens unique, souvent, et sur beaucoup de documents** —
probablement une convention d'écriture (apostrophe, tiret, espace avant ``;``) et
non une erreur de lecture. Placée en tête du rapport : ces écarts font bouger les
taux ; il faut les trancher avant de les lire. Une heuristique, dite comme telle ;
les seuils sont ceux du payload. Aucun scalaire de classement (pas de glossaire).
"""

from __future__ import annotations

from cinoc.domain.corpus import TranscriptionDeclaration
from cinoc.evaluation.analysis import SignInventoryPayload, SignRow
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.sign_inventory import declaration_status
from cinoc.reports.engine_badges import engine_cell, engine_order
from cinoc.reports.html import escape, localized
from cinoc.reports.section import Html, SectionContext
from cinoc.reports.sections._payload import render_payload_section

_VERDICT = {
    "reference_only": ("seulement dans la vérité terrain", "only in the ground truth"),
    "several": ("plusieurs chaînes", "several pipelines"),
    "one": ("une chaîne", "one pipeline"),
}


def _sign_cell(sign: str) -> str:
    """Le signe, et son point de code quand c'est un caractère seul (une espace
    insécable ou un tiret se ressemblent à l'œil)."""
    code = f' <span class="muted">U+{ord(sign):04X}</span>' if len(sign) == 1 else ""
    return f'<td class="disp"><code>{escape(sign)}</code>{code}</td>'


#: La lecture d'un signe que la déclaration de la VT tranche (K3b, D-450).
_DECLARATION = {
    "declared": ("convention déclarée", "declared convention"),
    "contradicted": ("déclaration contredite", "declaration contradicted"),
}


def _row(
    row: SignRow, lang: str, transcription: TranscriptionDeclaration | None
) -> str:
    fr, en = _VERDICT[row.verdict]
    status = declaration_status(row, transcription)
    css = ""
    if status is not None:
        fr_d, en_d = _DECLARATION[status]
        if status == "declared":
            # Déclarée : plus une question ; la lecture brute reste, en discret.
            fr, en = fr_d, en_d
            css = ' class="muted"'
        else:
            fr = f"<strong>{fr_d}</strong> ({fr})"
            en = f"<strong>{en_d}</strong> ({en})"
    cells = "".join(
        f'<td class="num-cell{"" if not p.flagged else " flagged"}">'
        f'{"<strong>" if p.flagged else ""}{p.count}'
        f'{"</strong>" if p.flagged else ""} '
        f'<span class="muted">({p.documents})</span></td>'
        for p in row.pipelines
    )
    return (
        f"<tr{css}>{_sign_cell(row.sign)}"
        f'<td class="num-cell">{row.reference_count} '
        f'<span class="muted">({row.reference_documents})</span></td>'
        f"{cells}<td>{localized(lang, fr, en)}</td></tr>"
    )


def _block(
    view: str,
    payload: SignInventoryPayload,
    lang: str,
    transcription: TranscriptionDeclaration | None,
) -> str:
    order = engine_order(payload.pipelines)
    head = "".join(
        f'<th class="num-cell">{engine_cell(p, order.get(p, 0))}</th>'
        for p in payload.pipelines
    )
    th_sign = localized(lang, "Signe", "Sign")
    th_ref = localized(lang, "Vérité terrain", "Ground truth")
    th_reading = localized(lang, "Lecture", "Reading")
    intro = localized(
        lang,
        "<p>Écarts d'écriture <strong>à sens unique</strong> entre la vérité "
        "terrain et les sorties : probablement des conventions, non des erreurs de "
        "lecture. À trancher avant de lire les chiffres : tel quel, chaque "
        "occurrence compte comme une erreur. Cellule : occurrences (documents) ; "
        "en gras, l'écart franchit les seuils. « ␣; » : espace avant « ; » ; « «␣ » : "
        "espace après « « ».</p>",
        "<p><strong>One-sided</strong> writing differences between the ground "
        "truth and the outputs: probably conventions, not reading errors. Settle "
        "them before reading the figures: as is, each occurrence counts as an "
        "error. Cell: occurrences (documents); in bold, the gap passes the "
        "thresholds. “␣;”: space before “;”; “«␣”: space after “«”.</p>",
    )
    thresholds = localized(
        lang,
        f"Heuristique, sans équivalent publié. Un signe est signalé quand son côté "
        f"le plus fréquent compte au moins {payload.min_count} occurrences dans au "
        f"moins {payload.min_documents} documents, et que (max + 1) / (min + 1) ≥ "
        f"{payload.ratio:g}. Corpus : {payload.n_documents} documents. "
        f"{payload.n_flagged} signe(s) signalé(s), "
        f"{len(payload.signs)} affiché(s).",
        f"Heuristic, no published equivalent. A sign is flagged when its more "
        f"frequent side has at least {payload.min_count} occurrences in at least "
        f"{payload.min_documents} documents, and (max + 1) / (min + 1) ≥ "
        f"{payload.ratio:g}. Corpus: {payload.n_documents} documents. "
        f"{payload.n_flagged} sign(s) flagged, {len(payload.signs)} shown.",
    )
    rows = "".join(_row(row, lang, transcription) for row in payload.signs)
    if transcription is not None and (
        transcription.conventions or transcription.no_space_before
    ):
        intro += localized(
            lang,
            "<p>« Convention déclarée » : la vérité terrain déclare cette écriture, "
            "l'écart est attendu et n'est plus une question ; « déclaration "
            "contredite » : les données disent autre chose que la déclaration.</p>",
            "<p>“Declared convention”: the ground truth declares this writing, the "
            "difference is expected and no longer a question; “declaration "
            "contradicted”: the data say otherwise.</p>",
        )
    return (
        f"<h3>{view}{localized(lang, 'signes à sens unique', 'one-sided signs')}"
        f"</h3>\n{intro}"
        '<table class="data">\n<thead><tr>'
        f"<th>{th_sign}</th>"
        f'<th class="num-cell">{th_ref}</th>{head}'
        f"<th>{th_reading}</th></tr></thead>\n"
        f"<tbody>{rows}</tbody>\n</table>\n"
        f'<p class="muted">{thresholds}</p>\n'
    )


class SignInventorySection:
    """Les écarts d'écriture à sens unique, avant les scores (lecture seule)."""

    name = "sign_inventory"
    requires: tuple[str, ...] = ()

    def render(self, result: RunResult, ctx: SectionContext) -> Html | None:
        corpus = result.manifest.corpus
        declared = None if corpus is None else corpus.transcription
        return render_payload_section(
            result,
            ctx,
            payload_type=SignInventoryPayload,
            title=localized(
                ctx.lang,
                "Écarts systématiques à trancher avant de lire les chiffres",
                "Systematic differences to settle before reading the figures",
            ),
            block=lambda view, payload: _block(
                view, payload, ctx.lang, declared
            ),
        )


__all__ = ["SignInventorySection"]
