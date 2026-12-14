"""La page HTML de ``cinoc inspect`` (D-419) : des découpages dessinés sur leurs
images, sans vérité terrain ni chiffre de qualité.

Le dessin est celui de la fiche d'un document (``sections._layout_view``), avec le
style et le script du rapport. Au-dessus de chaque page, ce qui se compte sans juger :
le nombre de zones dessinées de chaque découpage, et ce qui n'a pas pu l'être, avec
son motif.

Deux saveurs d'un même rendu (D-422) : le **fichier** autonome, et la page **servie**
par ``cinoc serve``, qui ajoute sous chaque page, découpage par découpage, l'avis du
carnet de revue et de quoi en donner un (:class:`Review`). Le formulaire reste caché
sans script ; les règles (qui peut valider un découpage) sont celles du carnet.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from cinoc.evaluation.qc_payloads import LayoutPageView
from cinoc.reports.embedded import inline_script
from cinoc.reports.html import escape, localized, render_document
from cinoc.reports.section import Html
from cinoc.reports.sections._layout_view import layout_block

#: Les avis qu'on donne d'un découpage, dans l'ordre des boutons.
_VERDICTS = (
    ("decoupage_bon", "Découpage bon", "Good layout"),
    ("a_resegmenter", "À resegmenter", "Re-segment"),
)
_LABELS = {k: (fr, en) for k, fr, en in _VERDICTS} | {"a_voir": ("À voir", "To check")}


@dataclass(frozen=True)
class Said:
    """Le dernier avis du carnet sur un découpage d'une page."""

    status: str | None
    author: str
    at: str
    text: str
    #: Écrit sur une autre version de l'inspection (découpage refait depuis).
    stale: bool
    #: Avis plus anciens sur le même découpage.
    earlier: int
    #: Un constat d'agent (MCP, D-430) : une proposition à juger, pas un avis.
    agent: bool = False


@dataclass(frozen=True)
class Review:
    """La saveur servie : où écrire un avis (``None`` : en lecture, mode public),
    et le dernier avis de chaque ``(document, découpage)``."""

    endpoint: str | None
    said: Mapping[tuple[str, str], Said]


def _said(review: Review, document: str, view: str, lang: str) -> str:
    last = review.said.get((document, view))
    if last is None:
        return localized(lang, "pas encore d'avis", "no review yet")
    parts = [
        f'<span class="badge">{escape(localized(lang, *_LABELS[last.status]))}</span>'
        if last.status in _LABELS
        else "",
        localized(lang, "constat d'agent, à juger", "agent finding, to be judged")
        if last.agent
        else "",
        escape(f"{last.author}, {last.at}"),
        f"« {escape(last.text)} »" if last.text else "",
        localized(lang, "sur une autre inspection", "on another inspection")
        if last.stale
        else "",
        localized(lang, f"{last.earlier} avis avant", f"{last.earlier} earlier")
        if last.earlier
        else "",
    ]
    return " · ".join(p for p in parts if p)


def _review(page: LayoutPageView, review: Review, lang: str) -> str:
    rows = []
    for layer in page.layers:
        buttons = "".join(
            f'<button class="btn btn-sm" type="submit" name="status" value="{k}">'
            f"{escape(localized(lang, fr, en))}</button>"
            for k, fr, en in _VERDICTS
        )
        said = _said(review, page.document_id, layer.name, lang)
        rows.append(
            f'<div class="seg-review"><p><code>{escape(layer.name)}</code> : {said}</p>'
        )
        if review.endpoint is None:
            rows.append("</div>")
            continue
        rows.append(
            f'<form class="note-form" data-endpoint="{escape(review.endpoint)}" '
            f'data-document="{escape(page.document_id)}" '
            f'data-view="{escape(layer.name)}" hidden>'
            f'<input class="input" type="text" name="text" maxlength="4000" '
            f'placeholder="{localized(lang, "note (facultative)", "note (optional)")}">'
            f'<input class="input" type="text" name="author" maxlength="80" '
            f'value="{localized(lang, "personne", "person")}">'
            f'{buttons}<p class="note-error seg-note" role="alert"></p></form></div>'
        )
    return "".join(rows)


def _page(
    page: LayoutPageView,
    number: int,
    image: str | None,
    notes: Sequence[tuple[str, str]],
    review: Review | None,
    lang: str,
) -> str:
    counts = " · ".join(
        f"<code>{escape(layer.name)}</code> : {len(layer.boxes)} "
        + localized(lang, "zones", "regions")
        for layer in page.layers
    )
    missing = "".join(
        f'<p class="seg-note"><code>{escape(view)}</code> : {escape(detail)}</p>'
        for view, detail in notes
    )
    no_image = (
        ""
        if image
        else '<p class="seg-note">'
        + localized(lang, "Image illisible.", "Unreadable image.")
        + "</p>"
    )
    said = _review(page, review, lang) if review is not None else ""
    return (
        f'<section class="sec" id="p{number}"><h2>{escape(page.document_id)}</h2>'
        f"<p>{counts}</p>{missing}{no_image}"
        f"{layout_block(page, image, '', lang)}{said}</section>"
    )


def render_inspection(
    pages: Sequence[LayoutPageView],
    *,
    images: Mapping[str, str],
    notes: Sequence[tuple[str, str, str]] = (),
    title: str,
    lang: str = "fr",
    review: Review | None = None,
    scripts: Sequence[str] = (),
) -> str:
    """Le document autonome : ``images`` (document → URI), ``notes`` ``(document,
    découpage, remarque)`` ; dans la saveur servie, ``review`` et les ``scripts``
    (URL) qui écrivent les avis. Mêmes entrées, mêmes octets."""
    links = " · ".join(
        f'<a href="#p{k}">{escape(page.document_id)}</a>'
        for k, page in enumerate(pages, 1)
    )
    intro = localized(
        lang,
        "Découpages montrés sans vérité terrain : aucune note, à juger à l'œil.",
        "Layouts shown without ground truth: no score, to be judged by eye.",
    )
    body = (
        f'<section class="sec"><h1>{escape(title)}</h1><p>{intro}</p>'
        f"<p>{links}</p></section>"
        + "".join(
            _page(
                page,
                k,
                images.get(page.document_id),
                [(v, d) for doc, v, d in notes if doc == page.document_id],
                review,
                lang,
            )
            for k, page in enumerate(pages, 1)
        )
    )
    footer = inline_script("report.js") + "".join(
        f'<script src="{escape(src)}"></script>' for src in scripts
    )
    return render_document(title, Html(body), footer=Html(footer), lang=lang)


__all__ = ["Review", "Said", "render_inspection"]
