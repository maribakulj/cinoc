"""Les pages d'un run, pour les relire une à une (couche 6) : le taux d'erreur
publié de chacune par chaîne, son avis, et l'ordre dans lequel on les parcourt.

Rien n'est calculé ici : les taux sont les observations du ``RunResult`` (celles
que trie ``cinoc query --order``), les avis sont ceux du carnet
(``app.notebook``). La liste des pages et la page d'un document partagent cet
ordre : « Suivante » mène à la ligne d'après de la liste.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from cinoc.app.indexed_metrics import INDEXED_METRIC, REGION_METRICS
from cinoc.app.notebook import PageReview, Status
from cinoc.evaluation.result import RunResult

#: ``page`` : par identifiant ; ``worst`` : la pire chaîne de chaque page d'abord.
PageOrder = Literal["page", "worst"]
PAGE_ORDERS: tuple[PageOrder, ...] = ("page", "worst")

#: Les taux d'erreur par page, dans l'ordre où l'index des erreurs les retient.
_METRICS = (INDEXED_METRIC, *REGION_METRICS)


@dataclass(frozen=True)
class RunPage:
    """Un document du run sous la vue choisie."""

    document: str
    #: Par chaîne : le taux publié, ``None`` si la page n'a pas de valeur.
    values: Mapping[str, float | None]
    status: Status | None
    pending: int

    @property
    def worst(self) -> float | None:
        return max((v for v in self.values.values() if v is not None), default=None)


@dataclass(frozen=True)
class RunPages:
    """Les pages d'un run sous une vue, dans l'ordre demandé."""

    #: Les vues qui publient un taux d'erreur par page.
    views: tuple[str, ...]
    view: str | None
    metric: str | None
    pipelines: tuple[str, ...]
    pages: tuple[RunPage, ...]

    def around(self, document: str) -> tuple[int | None, str | None, str | None]:
        """Le rang (à partir de 1) de ``document``, la page d'avant et celle
        d'après ; ``(None, None, None)`` s'il n'est pas dans la liste."""
        names = [page.document for page in self.pages]
        if document not in names:
            return None, None, None
        at = names.index(document)
        return (
            at + 1,
            names[at - 1] if at else None,
            names[at + 1] if at + 1 < len(names) else None,
        )


def run_pages(
    result: RunResult,
    reviews: Mapping[str, PageReview],
    *,
    view: str | None = None,
    order: PageOrder = "page",
    pending_only: bool = False,
) -> RunPages:
    """Les pages de ``result`` sous ``view`` (la première qui publie un taux
    d'erreur si ``None`` ou inconnue). ``pending_only`` : celles qui attendent une
    personne. Une page sans valeur est à la fin de l'ordre ``worst``."""
    metrics = {
        spec.name: metric
        for spec in result.manifest.view_specs
        if (metric := next((m for m in _METRICS if m in spec.metric_names), None))
    }
    chosen = view if view in metrics else next(iter(metrics), None)
    metric = None if chosen is None else metrics[chosen]
    values: dict[str, dict[str, float | None]] = {
        document.document_id: {} for document in result.documents
    }
    pipelines: dict[str, None] = {}
    for document in result.viewed_documents:
        if document.view != chosen:
            continue
        pipelines.setdefault(document.pipeline)
        values[document.document_id][document.pipeline] = next(
            (s.value for s in document.scores if s.metric == metric), None
        )
    none = PageReview(status=None, pending=0)
    pages = [
        RunPage(
            document=name,
            values=found,
            status=reviews.get(name, none).status,
            pending=reviews.get(name, none).pending,
        )
        for name, found in values.items()
    ]
    if pending_only:
        pages = [page for page in pages if page.pending]
    pages.sort(key=lambda page: page.document)
    if order == "worst":
        pages.sort(key=lambda p: -1.0 if p.worst is None else p.worst, reverse=True)
    return RunPages(
        views=tuple(metrics),
        view=chosen,
        metric=metric,
        pipelines=tuple(pipelines),
        pages=tuple(pages),
    )


__all__ = ["PAGE_ORDERS", "PageOrder", "RunPage", "RunPages", "run_pages"]
