"""La page « Taux par type » d'un rapport servi (couche 8) : le contexte de
``error_rates.html``, sans script — cocher, recalculer, partager l'URL.

Aucun calcul ici : les valeurs sont celles de ``app.error_rates``."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote, urlencode

from cinoc.app.error_index import ErrorIndexError, index_path_for
from cinoc.app.error_rates import PipelineRates, RatesPage, RatesQuery, error_rates
from cinoc.app.error_search import describe_index
from cinoc.app.error_types import Nature, load_error_types
from cinoc.app.notebook import Status
from cinoc.interfaces.web.i18n import strings_for

#: Ce qu'on peut écarter d'un geste : ce qui n'est pas une lecture fausse.
_NATURES: tuple[Nature, ...] = ("convention", "truth")
_STATUSES: tuple[Status, ...] = ("vt_fausse", "tolerable")

Percent = Callable[[float | None], str]
Link = Callable[[str, str], str]


def error_rates_context(
    name: str, origin: Path, query: RatesQuery, lang: str
) -> dict[str, object]:
    """Le contexte de la page pour le rapport ``name``, d'origine ``origin``."""
    t = strings_for(lang)
    base = f"/reports/{quote(name, safe='')}"
    context: dict[str, object] = {
        "report_name": name,
        "base": base,
        "query": query,
        "natures": {n: t[f"errors_nature_{n}"] for n in _NATURES},
        "statuses": {s: t[f"note_status_{s}"] for s in _STATUSES},
        "missing": not index_path_for(origin).is_file(),
        "problem": None,
        "build_command": f"cinoc errors build {origin.name} "
        "--spec <config.yaml> --resume-dir <cache>",
    }
    if context["missing"]:
        return context
    try:
        index = describe_index(origin)
        page = error_rates(origin, query)
    except ErrorIndexError as exc:
        context["problem"] = str(exc)
        return context

    def percent(rate: float | None) -> str:
        if rate is None:
            return "—"
        shown = "< 0.01 %" if 0 < rate < 5e-5 else f"{100 * rate:.2f} %"
        return shown.replace(".", ",") if lang == "fr" else shown

    def link(pipeline: str, error_type: str) -> str:
        chosen = {"view": page.view, "pipeline": pipeline, "error_type": error_type}
        return f"{base}/errors?" + urlencode({**chosen, "lang": lang})

    context.update(
        page=page,
        views=index.views,
        all_pipelines=index.pipelines,
        chains=[_chain(p, percent) for p in page.pipelines],
        rows=_rows(page, load_error_types().labels(lang), percent, link),
    )
    return context


def _chain(pipeline: PipelineRates, percent: Percent) -> dict[str, object]:
    return {
        "name": pipeline.pipeline,
        "rate": percent(pipeline.rate),
        "kept": percent(pipeline.kept_rate),
        "clean": pipeline.clean,
        "kept_clean": pipeline.kept_clean,
        "documents": pipeline.documents,
    }


def _rows(
    page: RatesPage, labels: dict[str, str], percent: Percent, link: Link
) -> list[dict[str, object]]:
    """Un type par ligne, une chaîne par colonne ; les types les plus lourds (la
    plus grande part, toutes chaînes confondues) d'abord."""
    types = load_error_types()
    cells = {p.pipeline: {t.error_type: t for t in p.types} for p in page.pipelines}
    weight: dict[str, float] = {}
    for found in cells.values():
        for error_type, rate in found.items():
            weight[error_type] = max(weight.get(error_type, 0.0), rate.share or 0.0)
    return [
        {
            "id": error_type,
            "label": labels[error_type],
            "nature": types.nature(error_type),
            "cells": [
                None
                if (cell := found.get(error_type)) is None
                else {
                    "share": percent(cell.share),
                    "occurrences": cell.occurrences,
                    "out": cell.dropped == cell.edits,
                    "partly": 0 < cell.dropped < cell.edits,
                    "href": link(pipeline, error_type),
                }
                for pipeline, found in cells.items()
            ],
        }
        for error_type in sorted(weight, key=lambda e: (-weight[e], e))
    ]


__all__ = ["error_rates_context"]
