"""Routeur des **vues de la coquille** (couche 8) : Runs · Nouveau run · Moteurs.

Rendu **serveur** (Jinja2 + tokens/polices du design) ; « Nouveau run » ajoute
un **JS léger auto-hébergé** (EventSource pour le SSE) — toujours pas de SPA. La
page « Moteurs » est, elle, **100 % rendue serveur** (aucun JS) : elle lit l'état
des moteurs (`app.engines`) côté serveur. L'historique se lit depuis les Runs.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from cinoc.adapters.corpus.htr_united import HTRUnitedCatalogue, fetch_catalogue
from cinoc.adapters.corpus.huggingface import (
    CuratedDatasetRef,
    HuggingFaceCatalogue,
    HuggingFaceDataset,
    discover_curated,
)
from cinoc.adapters.storage.history_store import (
    HistoryRecord,
    HistorySchemaError,
    HistoryStore,
    SeriesKey,
)
from cinoc.adapters.storage.job_store import Job
from cinoc.app import resolve_code_version
from cinoc.app.alto_corpus import carries_source_alto
from cinoc.app.alto_store import AltoStore
from cinoc.app.corpus_upload import CorpusStore, upload_zip_limit
from cinoc.app.engines import StatusProvider
from cinoc.app.error_index import index_path_for
from cinoc.app.evaluation_views import metric_profile_catalog
from cinoc.app.history import series_insight
from cinoc.app.layered_page import Reading
from cinoc.app.notebook import page_reviews
from cinoc.app.qc_recipe import QC_CHAINS, QC_UNITS
from cinoc.app.run_pages import PageOrder
from cinoc.app.security import PathSecurityError
from cinoc.domain.artifacts import ArtifactType
from cinoc.formats.text import NORMALIZATION_PROFILES
from cinoc.interfaces.web._cache import TTLCache
from cinoc.interfaces.web.catalog import (
    available_reports,
    report_image_root,
    report_origin,
    resolve_report,
)
from cinoc.interfaces.web.i18n import normalize_lang, strings_for
from cinoc.interfaces.web.routers._document_page import (
    PageChoice,
    document_page_context,
)
from cinoc.interfaces.web.routers._errors_page import (
    ErrorFilters,
    errors_page_context,
)
from cinoc.interfaces.web.routers._pages_page import pages_page_context
from cinoc.interfaces.web.routers._runs_page import (
    RunSummaries,
    comparison_context,
    runs_page_context,
)
from cinoc.interfaces.web.routers._summary_page import summary_page_context
from cinoc.interfaces.web.sparkline import sparkline_svg

logger = logging.getLogger(__name__)

#: TTL des catalogues de découverte (F1) : la page Bibliothèque ne refetch plus
#: à chaque chargement. Fenêtre courte — la fraîcheur prime sur le cache.
_CATALOGUE_TTL_SECONDS = 300.0

#: Vues **vivantes** : id de nav → chemin. (La segmentation n'a plus de page
#: dédiée : elle se compose comme une chaîne du lanceur.)
_VIEW_PATHS = {
    "library": "/library",
    "reports": "/",
    "benchmark": "/benchmark",
    "history": "/history",
    "engines": "/engines",
}
#: Le menu : lancer, lire, puis ce dont les deux ont besoin.
_NAV_IDS = ("benchmark", "reports", "library", "engines")


def _nav_items(
    t: dict[str, str],
    lang: str,
    active: str,
    metas: dict[str, str],
) -> list[dict[str, str]]:
    """Construit les entrées du menu."""
    items: list[dict[str, str]] = []
    for nav_id in _NAV_IDS:
        items.append(
            {
                "id": nav_id,
                "label": t[f"nav_{nav_id}"],
                "state": "active" if nav_id == active else "link",
                "href": f"{_VIEW_PATHS[nav_id]}?lang={lang}",
                "meta": metas.get(nav_id, ""),
            }
        )
    return items


def _corpora_summaries(corpus_store: CorpusStore | None) -> list[dict[str, object]]:
    """Résumés des corpus enregistrés pour l'UI Bibliothèque/Benchmark."""
    if corpus_store is None:
        return []
    summaries: list[dict[str, object]] = []
    for cid, spec in corpus_store.list_corpora():
        docs = spec.documents
        summaries.append(
            {
                "id": cid,
                "name": spec.name,
                "n_documents": len(docs),
                "n_ground_truth": sum(1 for doc in docs if doc.ground_truths),
                # Ce que demandent « corriger un ALTO » et « contrôler une
                # segmentation » : la page n'y propose pas un corpus sans lui.
                "alto": carries_source_alto(spec),
                "layout": any(doc.gt_for(ArtifactType.LAYOUT) for doc in docs),
                "preview_ids": [doc.id for doc in docs[:3]],
                "source": spec.metadata.get("source", ""),
                "language": spec.metadata.get("language", ""),
            }
        )
    return summaries


def _cer_trends(
    history_store: HistoryStore, records: tuple[HistoryRecord, ...]
) -> list[dict[str, object]]:
    """Sparklines CER : une série chronologique par (corpus, profil, politique,
    qualité, pipeline, vue).

    Données réelles du store (``history``) — aucune ré-agrégation ici : la
    tendance (pente et son test, ``linregress``) et la rupture (Pettitt)
    viennent d'``app.history`` (couche 6). La clé de série est celle du store
    (D-288, D-313) : deux corpus, deux profils ou deux politiques d'échec ne
    partagent jamais une courbe, et chaque courbe nomme la qualité et la politique
    qu'elle suit.
    Ordre stable (première apparition dans ``records``, plus récent d'abord).
    """
    seen: set[SeriesKey] = set()
    trends: list[dict[str, object]] = []
    for record in records:
        if record.metric != "cer":
            continue
        key = record.series
        if key in seen:
            continue
        seen.add(key)
        series = history_store.history(key, "cer")
        values = [s.value for s in series]
        insight = series_insight(series)
        trends.append(
            {
                "pipeline": record.pipeline,
                "view": record.view,
                "corpus": record.corpus_name,
                "profile": record.normalization_profile,
                "failure_policy": record.failure_policy,
                "quality": record.principal_quality,
                "latest": values[-1] if values else None,
                "n": len(values),
                "svg": sparkline_svg(values),
                "slope": (
                    insight.trend.slope_per_day
                    if insight.trend is not None
                    else None
                ),
                "r_squared": (
                    insight.trend.r_squared if insight.trend is not None else None
                ),
                # La pente porte son test (``linregress``) : p absente à 2 runs,
                # sinon publiée comme un nombre, étiquetée exploratoire.
                "p_value": (
                    insight.trend.p_value if insight.trend is not None else None
                ),
                # Rupture affichée dès que le test de Pettitt est calculable,
                # avec sa p, quelle que soit sa valeur : filtrer sur la p serait
                # un verdict implicite (révision n° 7).
                "rupture": (
                    {
                        "run_id": insight.rupture_run_id,
                        "delta": insight.rupture.delta,
                        "p_value": insight.rupture.p_value,
                    }
                    if insight.rupture is not None
                    else None
                ),
            }
        )
    return trends


def build_home_router(
    reports_dir: Path,
    templates: Jinja2Templates,
    *,
    statuses: StatusProvider,
    third_party: StatusProvider,
    history_store: HistoryStore,
    corpus_store: CorpusStore | None = None,
    curated_author: str | None = None,
    public_mode: bool = False,
    alto_store: AltoStore | None = None,
    deposit_dir: Path | None = None,
    uploads_dir: Path | None = None,
    inspections_dir: Path | None = None,
    jobs: Callable[[], tuple[Job, ...]] = tuple,
) -> APIRouter:
    """Construit le routeur des vues de la coquille (monté par ``create_app``).

    ``deposit_dir`` et ``uploads_dir`` : ceux du routeur des rapports — de
    quoi retrouver l'original d'un rapport déposé (``report_origin``) ;
    ``inspections_dir`` : les inspections à juger, listées sous les runs ;
    ``jobs`` : les runs lancés depuis cette instance, du plus récent au plus
    ancien. **Jamais montrés en mode public** : l'identifiant d'un job suffit à
    l'arrêter, un visiteur n'a pas à recevoir celui d'un autre."""
    router = APIRouter()
    summaries = RunSummaries(reports_dir)
    app_version = resolve_code_version()
    zip_cap_mb = upload_zip_limit(public_mode=public_mode) // 2**20
    # Caches TTL partagés par toutes les requêtes /library (F1) : fin du fetch
    # réseau à chaque chargement. HTR-United (index, indépendant de la requête)
    # et HuggingFace (par requête ``q``).
    htr_cache: TTLCache[str, HTRUnitedCatalogue] = TTLCache(_CATALOGUE_TTL_SECONDS)
    hf_cache: TTLCache[str, tuple[HuggingFaceDataset, ...]] = TTLCache(
        _CATALOGUE_TTL_SECONDS
    )
    # Datasets curés du compte HF configuré (``CINOC_HF_AUTHOR``) : découverts par
    # tag de convention, mis en cache TTL comme les autres catalogues distants.
    curated_cache: TTLCache[str, tuple[CuratedDatasetRef, ...]] = TTLCache(
        _CATALOGUE_TTL_SECONDS
    )

    def _base_context(
        lang: str, active: str, metas: dict[str, str]
    ) -> dict[str, object]:
        t = strings_for(lang)
        engine_list = tuple(statuses())
        n_ready = sum(1 for status in engine_list if status.available)
        metas = {"engines": f"{n_ready}/{len(engine_list)}", **metas}
        active_job = next((j for j in _jobs() if not j.state.is_terminal), None)
        return {
            "lang": lang,
            "t": t,
            "primary_nav": _nav_items(t, lang, active, metas),
            "version": app_version,
            "view_path": _VIEW_PATHS[active],
            "active_job": active_job,
            # Les imports distants fetchent côté serveur → masqués en mode public
            # (l'endpoint les refuse de toute façon : 403).
            "public_mode": public_mode,
        }

    def _jobs() -> tuple[Job, ...]:
        return () if public_mode else jobs()

    def _shown_jobs() -> list[Job]:
        """Les runs en cours ; à défaut, le dernier s'il n'a pas abouti — un run
        fini est dans la liste, un run échoué n'y sera jamais."""
        launched = _jobs()
        running = [j for j in launched if not j.state.is_terminal]
        return running or [j for j in launched[:1] if j.report_name is None]

    @router.get("/", response_class=HTMLResponse)
    def home(request: Request, lang: str = "fr", q: str = "") -> HTMLResponse:
        """Les runs servis, résumés ; ``q`` filtre côté serveur."""
        lang = normalize_lang(lang)
        known = summaries.all()

        def links(name: str) -> dict[str, str | None]:
            """Les liens qui n'existent que si leur fichier existe : pas de lien
            mort dans la liste (ALTO produit, index des erreurs, D-408)."""
            base = f"/reports/{quote(name, safe='')}"
            has_alto = alto_store is not None and alto_store.has(name)
            origin = _origin(name)
            has_index = index_path_for(origin).is_file()
            waiting = sum(1 for r in page_reviews(origin).values() if r.pending)
            return {
                "pages_href": f"{base}/pages?lang={lang}",
                "pending_href": (
                    f"{base}/pages?pending=1&lang={lang}" if waiting else None
                ),
                "alto_href": f"{base}/alto.zip" if has_alto else None,
                "errors_href": f"{base}/errors?lang={lang}" if has_index else None,
            }

        context = _base_context(lang, "reports", {"reports": str(len(known))})
        context.update(runs_page_context(known, q.strip(), lang, links))
        context["jobs"] = _shown_jobs()
        context["inspections"] = [
            {"name": name, "href": f"/inspections/{quote(name, safe='')}?lang={lang}"}
            for name in (available_reports(inspections_dir) if inspections_dir else [])
        ]
        return templates.TemplateResponse(request, "home.html", context)

    @router.get("/compare", response_class=HTMLResponse)
    def compare(
        request: Request,
        run: Annotated[list[str] | None, Query()] = None,
        lang: str = "fr",
    ) -> HTMLResponse:
        """Deux runs servis côte à côte : la comparaison de ``cinoc compare``."""
        lang = normalize_lang(lang)
        context = _base_context(lang, "reports", {})
        context.update(comparison_context(reports_dir, run or (), lang))
        context["view_path"] = "/compare"
        return templates.TemplateResponse(request, "compare.html", context)

    @router.get("/benchmark", response_class=HTMLResponse)
    def benchmark(request: Request, lang: str = "fr") -> HTMLResponse:
        lang = normalize_lang(lang)
        context = _base_context(lang, "benchmark", {})
        # Le composeur est le catalogue de recettes, que la page lit à
        # ``/api/recipes`` (briques, réglages, disponibilité) : rien d'autre à
        # rendre ici que le corpus et les options de notation (D-298).
        # Le corpus est préparé dans la Bibliothèque ; ici on le sélectionne.
        context["corpora"] = _corpora_summaries(corpus_store)
        # Profils de normalisation lus **dynamiquement** depuis formats/text
        # (jamais figés en dur) ; le profil choisi alimente la vue d'évaluation.
        context["profiles"] = [
            {"name": p.name, "description": p.description}
            for p in NORMALIZATION_PROFILES.values()
        ]
        # Profils de métriques (colonnes de classement de la vue ``text``) :
        # même source que le plan (anti-vide) ; libellé self-documenté côté form.
        context["metric_profiles"] = metric_profile_catalog()
        # Le contrôle d'une segmentation : ses chaînes, fixées par le protocole, et
        # les unités où chacune sert. Elle lit un ALTO, comme la correction : deux
        # questions que le socle public n'exécute pas, et que sa page ne pose pas.
        t = strings_for(lang)
        context["questions"] = (
            [] if public_mode else ["compare", "segmentation", "alto"]
        )
        context["question_labels"] = {
            q: (t[f"launch_ask_{q}"], t[f"launch_ask_{q}_hint"])
            for q in ("compare", "segmentation", "alto")
        }
        context["campaign_chains"] = [
            (
                chain,
                t[f"launch_chain_{chain}"],
                t[f"launch_why_{chain}"],
                " ".join(unit for unit, chains in QC_UNITS.items() if chain in chains),
            )
            for chain in QC_CHAINS
        ]
        return templates.TemplateResponse(request, "benchmark.html", context)

    @router.get("/library", response_class=HTMLResponse)
    def library(request: Request, lang: str = "fr", q: str = "") -> HTMLResponse:
        lang = normalize_lang(lang)
        # Découverte best-effort : HTR-United (réseau → repli démo `is_demo`),
        # HuggingFace (socle de référence + API best-effort). Aucun blocage si
        # hors-ligne. Catalogues mis en cache TTL (F1) → pas de refetch par
        # chargement ; ``.search(q)`` de HTR-United reste en mémoire (gratuit).
        catalogue = htr_cache.get_or_compute("htr_united", fetch_catalogue)
        htr = catalogue.search(q) if q else catalogue.entries
        hf = hf_cache.get_or_compute(q, lambda: HuggingFaceCatalogue().search(q))
        # Datasets curés du compte configuré (apparaissent sans coller le repo_id).
        # Best-effort + TTL : compte absent → tuple vide (l'import manuel reste).
        curated: tuple[CuratedDatasetRef, ...] = ()
        if curated_author:
            author = curated_author
            curated = curated_cache.get_or_compute(
                author, lambda: discover_curated(author)
            )
        corpora = _corpora_summaries(corpus_store)
        context = _base_context(lang, "library", {"library": str(len(htr) + len(hf))})
        context["query"] = q
        context["corpora"] = corpora
        context["htr_entries"] = htr
        context["htr_is_demo"] = catalogue.is_demo
        context["hf_datasets"] = hf
        context["curated_datasets"] = curated
        context["n_corpora"] = len(corpora)
        context["n_htr"] = len(htr)
        context["n_hf"] = len(hf)
        context["n_pages"] = sum(int(c["n_documents"]) for c in corpora)  # type: ignore[call-overload]
        # Le plafond que le dépôt applique ici (D-310) — la page le dit, le refus
        # le redit dans sa langue.
        t = strings_for(lang)
        context["zip_meta"] = t["library_zip_meta"].format(max_mb=zip_cap_mb)
        context["zip_too_large"] = t["library_zip_too_large"].format(max_mb=zip_cap_mb)
        return templates.TemplateResponse(request, "library.html", context)

    def _origin(name: str) -> Path:
        return report_origin(
            resolve_report(reports_dir, name),
            deposit_dir=deposit_dir,
            uploads_dir=uploads_dir,
        )

    def _run_context(name: str, lang: str, tab: str) -> dict[str, object]:
        """Ce que partagent les pages d'un run : ses onglets, celui qui est
        ouvert, et la page que rouvre le choix de langue."""
        base = f"/reports/{quote(name, safe='')}"
        return {
            **_base_context(lang, "reports", {}),
            "run_base": base,
            "run_tab": tab,
            "view_path": f"{base}/{tab}",
        }

    @router.get("/reports/{name}/summary", response_class=HTMLResponse)
    def report_summary(
        request: Request, name: str, lang: str = "fr", view: str | None = None
    ) -> HTMLResponse:
        """Ce qu'on cherche d'abord dans un run, et ce qu'il ne montre pas
        (D-441) ; le rapport complet reste à ``/reports/{name}``."""
        lang = normalize_lang(lang)
        try:
            origin = _origin(name)
        except PathSecurityError as exc:
            raise HTTPException(status_code=404, detail="rapport introuvable") from exc
        context = _run_context(name, lang, "summary")
        image_root = uploads_dir
        if deposit_dir is not None and uploads_dir is not None:
            image_root = report_image_root(
                resolve_report(reports_dir, name),
                deposit_dir=deposit_dir,
                uploads_dir=uploads_dir,
            )
        context.update(
            summary_page_context(
                name, origin, lang, view=view or None, image_root=image_root
            )
        )
        return templates.TemplateResponse(request, "summary.html", context)

    @router.get("/reports/{name}/errors", response_class=HTMLResponse)
    def report_errors_page(
        request: Request,
        name: str,
        lang: str = "fr",
        view: str | None = None,
        pipeline: str | None = None,
        document: str | None = None,
        kind: str | None = None,
        error_type: str | None = None,
        reference: str | None = None,
        hypothesis: str | None = None,
        contains: str | None = None,
        tolerated: bool = False,
        group_by: str | None = None,
        offset: int = 0,
    ) -> HTMLResponse:
        """L'index des erreurs d'un rapport, filtré côté serveur (D-408)."""
        lang = normalize_lang(lang)
        try:
            origin = _origin(name)
        except PathSecurityError as exc:
            raise HTTPException(status_code=404, detail="rapport introuvable") from exc
        filters = ErrorFilters(
            view, pipeline, document, kind, error_type, reference, hypothesis,
            contains, tolerated, group_by, offset,
        )
        context = _run_context(name, lang, "errors")
        context.update(errors_page_context(name, origin, filters, lang))
        return templates.TemplateResponse(request, "errors.html", context)

    @router.get("/reports/{name}/pages", response_class=HTMLResponse)
    def report_pages(
        request: Request,
        name: str,
        lang: str = "fr",
        view: str | None = None,
        order: PageOrder = "page",
        pending: bool = False,
        offset: int = 0,
    ) -> HTMLResponse:
        """Les pages d'un run, leur taux d'erreur par chaîne et leur avis."""
        lang = normalize_lang(lang)
        try:
            origin = _origin(name)
        except PathSecurityError as exc:
            raise HTTPException(status_code=404, detail="rapport introuvable") from exc
        context = _run_context(name, lang, "pages")
        context.update(
            pages_page_context(
                name,
                origin,
                lang,
                view=view or None,
                order=order,
                pending=pending,
                offset=offset,
            )
        )
        return templates.TemplateResponse(request, "pages.html", context)

    @router.get("/reports/{name}/document/{document_id}", response_class=HTMLResponse)
    def report_document_page(
        request: Request,
        name: str,
        document_id: str,
        lang: str = "fr",
        view: str | None = None,
        pipeline: str | None = None,
        order: PageOrder = "page",
        layer: str | None = None,
        reading: Reading = "status",
    ) -> HTMLResponse:
        """Un document sous une vue : l'image, ses lignes face à ce qui y est lu
        (D-409, D-440), son carnet ; ses zones en calques (D-429)."""
        lang = normalize_lang(lang)
        try:
            origin = _origin(name)
        except PathSecurityError as exc:
            raise HTTPException(status_code=404, detail="rapport introuvable") from exc
        context = _run_context(name, lang, "pages")
        context.update(
            document_page_context(
                name,
                origin,
                document_id,
                PageChoice(view, pipeline, order, layer, reading),
                lang,
            )
        )
        context["view_path"] = (
            f"/reports/{quote(name, safe='')}/document/{quote(document_id, safe='')}"
        )
        return templates.TemplateResponse(request, "document.html", context)

    @router.get("/history", response_class=HTMLResponse)
    def history(request: Request, lang: str = "fr") -> HTMLResponse:
        lang = normalize_lang(lang)
        legacy = False
        try:
            records = history_store.all_records()
            # Régressions pour chaque (vue, métrique) enregistrée : lecture du
            # store, pas de ré-agrégation (cf. CLAUDE §8.3).
            pairs = sorted({(r.view, r.metric) for r in records})
            regressions = [
                reg
                for view, metric in pairs
                for reg in history_store.regressions(view, metric)
            ]
            trends = _cer_trends(history_store, records)
        except sqlite3.Error as exc:
            # Stockage indisponible (ex. dossier non inscriptible sur un Space) :
            # la page se dégrade au lieu de renvoyer une 500.
            logger.warning("[history] historique indisponible : %s", exc)
            records, regressions, trends = (), [], []
        except HistorySchemaError as exc:
            # Base d'avant la clé (corpus, profil) : refusée, et la page le dit.
            logger.warning("[history] %s", exc)
            records, regressions, trends, legacy = (), [], [], True
        t = strings_for(lang)
        context = _base_context(lang, "reports", {})
        context["view_path"] = "/history"
        context["legacy"] = legacy
        context["quality_names"] = {
            "conditional": t["history_quality_conditional"],
            "operational": t["history_quality_operational"],
        }
        context["records"] = records
        context["regressions"] = regressions
        context["trends"] = trends
        return templates.TemplateResponse(request, "history.html", context)

    @router.get("/engines", response_class=HTMLResponse)
    def engines(request: Request, lang: str = "fr") -> HTMLResponse:
        lang = normalize_lang(lang)
        engine_list = statuses()
        n_ready = sum(1 for s in engine_list if s.available)
        context = _base_context(lang, "engines", {})
        context["engines"] = engine_list
        context["n_ready"] = n_ready
        context["n_engines"] = len(engine_list)
        # Les modules tiers ne sont pas dans le catalogue écrit à la main : ils
        # sont **découverts**. Les taire ici rompait la parité avec
        # ``cinoc list engines``, qui les montre (D-224).
        context["third_party"] = list(third_party())
        return templates.TemplateResponse(request, "engines.html", context)

    return router


__all__ = ["build_home_router"]
