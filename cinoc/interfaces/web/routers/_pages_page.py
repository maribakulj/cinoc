"""La page « Pages » d'un run servi (couche 8) : chaque document, son taux d'erreur
par chaîne, son avis — et de quoi les ouvrir un à un, sans script.

Transport mince de ``cinoc.app.run_pages`` (D-440) ; l'ordre choisi ici suit le
lecteur : « Suivante », sur la page d'un document, mène à la ligne d'après.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote, urlencode

from cinoc.app.notebook import page_reviews
from cinoc.app.results import RunResultError, load_run_result
from cinoc.app.run_pages import PAGE_ORDERS, PageOrder, run_pages
from cinoc.interfaces.web.i18n import strings_for
from cinoc.interfaces.web.routers._runs_page import run_title
from cinoc.reports._numbers import fmt_pct

#: Lignes par page de la liste.
PAGE_SIZE = 200


def pages_page_context(
    name: str,
    origin: Path,
    lang: str,
    *,
    view: str | None,
    order: PageOrder,
    pending: bool,
    offset: int,
) -> dict[str, object]:
    """Le contexte de ``pages.html`` : une tranche de la liste, et les liens qui
    changent un choix à la fois."""
    t = strings_for(lang)
    base = f"/reports/{quote(name, safe='')}"
    context: dict[str, object] = {
        "run_title": name,
        "report_href": f"{base}?lang={lang}",
        "errors_href": f"{base}/errors?lang={lang}",
        "problem": None,
    }
    try:
        result = load_run_result(origin)
    except RunResultError as exc:
        return {**context, "problem": str(exc)}
    context["run_title"] = run_title(name, result.manifest.corpus_name)
    reviews = page_reviews(origin)
    listed = run_pages(result, reviews, view=view, order=order, pending_only=pending)
    start = max(offset, 0)
    shown = listed.pages[start : start + PAGE_SIZE]

    def link(**changes: object) -> str:
        kept: dict[str, object] = {
            "view": view,
            "order": order,
            "pending": "1" if pending else None,
            "lang": lang,
            **changes,
        }
        return f"{base}/pages?" + urlencode({k: v for k, v in kept.items() if v})

    def document_link(document: str) -> str:
        chosen = {"view": view, "order": order, "lang": lang}
        return f"{base}/document/{quote(document, safe='')}?" + urlencode(
            {k: v for k, v in chosen.items() if v}
        )

    return {
        **context,
        "listed": listed,
        "rows": [
            {
                "document": page.document,
                "href": document_link(page.document),
                "values": [
                    "—" if (v := page.values.get(p)) is None else fmt_pct(v, lang)
                    for p in listed.pipelines
                ],
                "status": page.status and t[f"note_status_{page.status}"],
                "pending": page.pending,
            }
            for page in shown
        ],
        "range": (start + 1 if shown else 0, start + len(shown), len(listed.pages)),
        "n_pending": sum(1 for review in reviews.values() if review.pending),
        "pending": pending,
        "order": order,
        "orders": {o: (t[f"pages_order_{o}"], link(order=o)) for o in PAGE_ORDERS},
        "views": {v: link(view=v) for v in listed.views},
        "all_href": link(pending=None),
        "pending_href": link(pending="1"),
        "prev_href": link(offset=max(start - PAGE_SIZE, 0)) if start else None,
        "next_href": link(offset=start + PAGE_SIZE)
        if start + PAGE_SIZE < len(listed.pages)
        else None,
    }


__all__ = ["PAGE_SIZE", "pages_page_context"]
