"""Les erreurs d'un run servi : les trier, en tirer des taux, les juger (couche 8).

Transport mince de ``app.error_search``, ``app.error_rates`` et
``app.error_judgement`` — les capacités de ``cinoc errors search|rates|judge`` :

- ``GET /reports/{name}/errors`` : la page Erreurs, filtrée côté serveur ;
- ``GET /reports/{name}/errors.csv`` : la même sélection, entière ;
- ``GET /reports/{name}/error-rates`` : la part de chaque type dans les taux, et ces
  taux sans les erreurs écartées ;
- ``POST /api/reports/{name}/judgements`` (CSRF) : le même avis sur plusieurs erreurs.

Monté par le routeur de la coquille, qui lui prête l'adresse d'un run et le contexte
de ses pages."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates

from cinoc.app.error_index import ErrorIndexError
from cinoc.app.error_judgement import Judgement, judge_places
from cinoc.app.error_rates import RatesQuery, error_rates
from cinoc.app.error_search import occurrences_csv
from cinoc.app.error_types import Nature
from cinoc.app.notebook import NotebookError, Status
from cinoc.app.security import PathSecurityError
from cinoc.interfaces.web.i18n import normalize_lang
from cinoc.interfaces.web.routers._error_rates_page import error_rates_context
from cinoc.interfaces.web.routers._errors_page import (
    ErrorFilters,
    errors_page_context,
    errors_query,
)
from cinoc.interfaces.web.security.csrf import csrf_protect


def rates_query(
    view: str | None = None,
    pipeline: Annotated[list[str] | None, Query()] = None,
    document: Annotated[list[str] | None, Query()] = None,
    without_type: Annotated[list[str] | None, Query()] = None,
    without_nature: Annotated[list[Nature] | None, Query()] = None,
    without_same_as: Annotated[list[str] | None, Query()] = None,
    without_status: Annotated[list[Status] | None, Query()] = None,
) -> RatesQuery:
    """Ce que demande l'URL d'un taux ; chaque paramètre se répète."""
    return RatesQuery(
        view=view or None,
        pipelines=tuple(pipeline or ()),
        documents=tuple(document or ()),
        without_types=tuple(without_type or ()),
        without_natures=tuple(without_nature or ()),
        without_same_as=tuple(without_same_as or ()),
        without_statuses=tuple(without_status or ()),
    )


def build_errors_router(
    templates: Jinja2Templates,
    origin_of: Callable[[str], Path],
    run_context: Callable[[str, str, str], dict[str, object]],
    *,
    public_mode: bool,
) -> APIRouter:
    router = APIRouter()

    def _origin(name: str) -> Path:
        try:
            return origin_of(name)
        except PathSecurityError as exc:
            raise HTTPException(status_code=404, detail="rapport introuvable") from exc

    @router.get("/reports/{name}/errors", response_class=HTMLResponse)
    def report_errors_page(
        request: Request,
        name: str,
        filters: Annotated[ErrorFilters, Depends()],
        lang: str = "fr",
    ) -> HTMLResponse:
        """L'index des erreurs d'un rapport, filtré côté serveur (D-408)."""
        lang = normalize_lang(lang)
        origin = _origin(name)
        context = run_context(name, lang, "errors")
        context.update(errors_page_context(name, origin, filters, lang))
        return templates.TemplateResponse(request, "errors.html", context)

    @router.get("/reports/{name}/errors.csv")
    def report_errors_csv(
        name: str, filters: Annotated[ErrorFilters, Depends()]
    ) -> Response:
        """Toute la sélection, une erreur par ligne."""
        try:
            content = occurrences_csv(_origin(name), errors_query(filters))
        except ErrorIndexError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return Response(
            content,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="erreurs.csv"'},
        )

    @router.get("/reports/{name}/error-rates", response_class=HTMLResponse)
    def report_error_rates_page(
        request: Request,
        name: str,
        query: Annotated[RatesQuery, Depends(rates_query)],
        lang: str = "fr",
    ) -> HTMLResponse:
        """Les taux par type d'erreur, et ces taux sans ce qu'on écarte."""
        lang = normalize_lang(lang)
        origin = _origin(name)
        context = run_context(name, lang, "error-rates")
        context.update(error_rates_context(name, origin, query, lang))
        return templates.TemplateResponse(request, "error_rates.html", context)

    @router.get("/api/reports/{name}/error-rates")
    def report_error_rates(
        name: str, query: Annotated[RatesQuery, Depends(rates_query)]
    ) -> dict[str, object]:
        """Les mêmes taux en JSON : ``cinoc errors rates --json``."""
        try:
            return error_rates(_origin(name), query).model_dump(mode="json")
        except ErrorIndexError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post(
        "/api/reports/{name}/judgements",
        status_code=201,
        dependencies=[Depends(csrf_protect)],
    )
    def judge_report_errors(name: str, judgement: Judgement) -> dict[str, int]:
        """Le même avis de personne sur chaque erreur nommée, au carnet du run.
        Refusé en mode public, comme une note."""
        if public_mode:
            raise HTTPException(
                status_code=403, detail="carnet en lecture (mode public)."
            )
        try:
            return {"judged": judge_places(_origin(name), judgement)}
        except (ErrorIndexError, NotebookError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    return router


__all__ = ["build_errors_router", "rates_query"]
