"""La page HTML de ``cinoc inspect`` (D-410) — couche 7 : des découpages dessinés
sur leurs images, sans vérité terrain ni chiffre de qualité.

Le dessin est celui de la fiche d'un document (``sections._layout_view``), avec le
style et le script du rapport. Au-dessus de chaque page, ce qui se compte sans juger :
le nombre de zones dessinées de chaque découpage, et ce qui n'a pas pu l'être, avec
son motif.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from cinoc.evaluation.qc_payloads import LayoutPageView
from cinoc.reports.embedded import inline_script
from cinoc.reports.html import escape, localized, render_document
from cinoc.reports.section import Html
from cinoc.reports.sections._layout_view import layout_block


def _page(
    page: LayoutPageView,
    number: int,
    image: str | None,
    notes: Sequence[tuple[str, str]],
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
    return (
        f'<section class="sec" id="p{number}"><h2>{escape(page.document_id)}</h2>'
        f"<p>{counts}</p>{missing}{no_image}"
        f"{layout_block(page, image, '', lang)}</section>"
    )


def render_inspection(
    pages: Sequence[LayoutPageView],
    *,
    images: Mapping[str, str],
    notes: Sequence[tuple[str, str, str]] = (),
    title: str,
    lang: str = "fr",
) -> str:
    """Le document autonome : ``images`` (document → URI), ``notes`` ``(document,
    découpage, remarque)``. Mêmes entrées, mêmes octets."""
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
                lang,
            )
            for k, page in enumerate(pages, 1)
        )
    )
    return render_document(
        title, Html(body), footer=Html(inline_script("report.js")), lang=lang
    )


__all__ = ["render_inspection"]
