"""Routeur vitrine : rendu d'un ``RunResult`` sauvé, en saveur **servie**.

Trois saveurs d'images coexistent, et cette route sert la troisième. Le rapport
**autonome** inline ses vignettes en data-URI, ce qui le plafonne à quelques
centaines de documents — au-delà, les suivants perdent leur aperçu **en
silence**. La saveur **dossier** (``bundle.zip``) écrit les dérivés à côté du
HTML. La saveur **servie** ne fait ni l'un ni l'autre : le HTML ne porte que des
**URL**, et les vignettes sont produites à la demande par
``/reports/{name}/image/{doc}``. Le navigateur ne charge que ce qu'il affiche
(les cartes portent déjà ``loading="lazy"``, et la galerie est paginée), donc un
run de milliers de pages se consulte sans plafond et sans HTML de plusieurs
dizaines de mégaoctets.

Le rapport lui-même n'a **rien** à savoir de tout ça : il reçoit un
``Mapping[document_id, href]``. C'est le seam qui rend les trois saveurs
possibles sans trois renderers.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response

from cinoc.adapters.images import crop_bytes, thumbnail_bytes
from cinoc.adapters.storage.error_index_store import GroupBy, OccurrenceOrder
from cinoc.app.alto_store import AltoStore
from cinoc.app.document_errors import line_box
from cinoc.app.error_index import ErrorIndexError, index_path_for
from cinoc.app.error_search import (
    OccurrenceQuery,
    group_occurrences,
    search_occurrences,
)
from cinoc.app.error_types import Nature
from cinoc.app.layered_page import LayerQuery, Reading, layered_page
from cinoc.app.notebook import NotebookError, NoteInput, Status, add_note
from cinoc.app.portable_paths import confine_image_refs
from cinoc.app.report_images import (
    build_report_zip,
    build_served_hrefs,
    image_ref_for,
)
from cinoc.app.results import RunResultError, load_run_result
from cinoc.app.run_query import MAX_LIMIT, ObservationQuery, RunQueryError, answer
from cinoc.app.security import PathSecurityError
from cinoc.evaluation.occurrences import OccurrenceKind
from cinoc.evaluation.result import RunResult
from cinoc.interfaces.web.catalog import (
    report_image_root,
    report_origin,
    resolve_report,
)
from cinoc.interfaces.web.security.csrf import csrf_protect
from cinoc.reports import default_report_renderer

#: Tailles servies : la vignette de galerie et le fac-similé de détail. Mêmes
#: valeurs que les saveurs inline/dossier — une même image doit avoir la même
#: définition quelle que soit la façon dont elle arrive au rapport.
_THUMBNAIL_PX = 280
_FACSIMILE_PX = 1100
#: La page agrandie par le lecteur : assez pour lire une petite écriture.
_LARGE_PX = 2600


def build_reports_router(
    reports_dir: Path,
    *,
    alto_store: AltoStore | None = None,
    image_root: Path | None = None,
    deposit_dir: Path | None = None,
    public_mode: bool = False,
) -> APIRouter:
    """Construit le routeur des rapports (monté par ``create_app``).

    ``alto_store`` (optionnel) sert les exports ALTO persistés d'un run via
    ``/reports/{name}/alto.zip`` ; absent → l'endpoint répond ``404``.
    ``image_root`` : racine contre laquelle se relisent les références d'image
    relatives d'un ``RunResult`` du serveur (celle que le ``JobRunner`` a donnée
    au run). ``deposit_dir`` : le dossier des rapports **déposés**
    (``--reports-dir``), racine des leurs (``report_image_root``, D-305).
    """
    router = APIRouter()

    def _load(name: str) -> tuple[RunResult, Path | None]:
        """Le ``RunResult`` servi et la racine de ses images, **confinées** à
        elle : un JSON déposé ne fait lire au serveur aucun fichier hors de sa
        racine (``confine_image_refs``). Lève ``PathSecurityError`` (introuvable
        ou hors zone) et ``RunResultError`` (illisible)."""
        path = resolve_report(reports_dir, name)
        result = load_run_result(path)
        root = image_root
        if deposit_dir is not None and image_root is not None:
            root = report_image_root(
                path, deposit_dir=deposit_dir, uploads_dir=image_root
            )
        if root is not None:
            result = confine_image_refs(result, root)
        return result, root

    @router.get("/reports/{name}", response_class=HTMLResponse)
    def get_report(name: str, lang: str = "fr") -> str:
        try:
            result, root = _load(name)
        except PathSecurityError as exc:
            # introuvable OU hors zone → même réponse (pas de fuite).
            raise HTTPException(status_code=404, detail="rapport introuvable") from exc
        except RunResultError as exc:
            raise HTTPException(status_code=500, detail="rapport illisible") from exc
        # Langue du glossaire pédagogique (fr par défaut ; en seul autre porté).
        report_lang = "en" if lang == "en" else "fr"
        quoted = quote(name, safe="")
        return default_report_renderer().render(
            result,
            title=f"Cinoc — {result.manifest.run_id}",
            lang=report_lang,
            images=build_served_hrefs(
                result,
                lambda doc: f"/reports/{quoted}/image/{quote(doc, safe='')}",
                image_root=root,
            ),
            facsimiles=build_served_hrefs(
                result,
                lambda doc: f"/reports/{quoted}/facsimile/{quote(doc, safe='')}",
                image_root=root,
            ),
        )

    @router.get("/api/reports/{name}/query")
    def query_report(
        name: str,
        document: str | None = None,
        view: str | None = None,
        metric: str | None = None,
        pipeline: Annotated[list[str] | None, Query()] = None,
        stratum: str | None = None,
        order: Literal["asc", "desc"] | None = None,
        limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, object]:
        """Interroger un run servi : la fonction de ``cinoc query`` et de l'outil
        MCP ``query`` (``cinoc.app.run_query.answer``, D-405)."""
        try:
            result, _ = _load(name)
        except (PathSecurityError, RunResultError) as exc:
            raise HTTPException(status_code=404, detail="rapport introuvable") from exc
        question = ObservationQuery(
            view=view,
            metric=metric,
            pipelines=tuple(pipeline or ()),
            stratum=stratum,
            order=order,
            limit=limit,
            offset=offset,
        )
        try:
            reply = answer(result, question, document=document)
        except RunQueryError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return reply.model_dump(mode="json")

    @router.get("/api/reports/{name}/errors")
    def report_errors(
        name: str,
        view: str | None = None,
        pipeline: Annotated[list[str] | None, Query()] = None,
        document: Annotated[list[str] | None, Query()] = None,
        kind: Annotated[list[OccurrenceKind] | None, Query()] = None,
        error_type: Annotated[list[str] | None, Query()] = None,
        nature: Annotated[list[Nature] | None, Query()] = None,
        reference: str | None = None,
        hypothesis: str | None = None,
        truth_word: str | None = None,
        read_word: str | None = None,
        contains: str | None = None,
        same_as: Annotated[list[str] | None, Query()] = None,
        unlike: Annotated[list[str] | None, Query()] = None,
        confirmed_by: Annotated[list[str] | None, Query()] = None,
        attested: bool | None = None,
        status: Annotated[list[Status] | None, Query()] = None,
        unjudged: bool = False,
        tolerated: bool = False,
        group_by: GroupBy | None = None,
        order: OccurrenceOrder = "text",
        limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, object]:
        """L'index des erreurs d'un run servi : la capacité de ``cinoc errors
        search`` et des outils MCP ``errors_*`` (D-406). L'index se construit
        en ligne de commande (``cinoc errors build``) : absent, ``404``."""
        try:
            path = resolve_report(reports_dir, name)
        except PathSecurityError as exc:
            raise HTTPException(status_code=404, detail="rapport introuvable") from exc
        # Un rapport déposé est servi depuis sa copie ; son index est resté
        # à côté de l'original (même règle que ses images, D-305).
        path = report_origin(path, deposit_dir=deposit_dir, uploads_dir=image_root)
        question = OccurrenceQuery(
            view=view,
            pipelines=tuple(pipeline or ()),
            documents=tuple(document or ()),
            kinds=tuple(kind or ()),
            error_types=tuple(error_type or ()),
            natures=tuple(nature or ()),
            same_as=tuple(same_as or ()),
            unlike=tuple(unlike or ()),
            confirmed_by=tuple(confirmed_by or ()),
            attested=attested,
            statuses=tuple(status or ()),
            unjudged=unjudged,
            reference=reference,
            hypothesis=hypothesis,
            truth_word=truth_word,
            read_word=read_word,
            contains=contains,
            tolerated=tolerated,
            order=order,
            limit=limit,
            offset=offset,
        )
        if not index_path_for(path).is_file():
            raise HTTPException(status_code=404, detail="index des erreurs absent")
        try:
            reply = (
                search_occurrences(path, question)
                if group_by is None
                else group_occurrences(path, question, group_by)
            )
        except ErrorIndexError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return reply.model_dump(mode="json")

    def _document_image(name: str, document_id: str, max_px: int) -> Response:
        """Vignette JPEG d'un document, produite à la demande.

        ``document_id`` sert de **clé de recherche** dans le ``RunResult``, jamais
        de chemin : un identifiant inventé ne désigne rien, il ne peut pas
        désigner autre chose. Une image distante ou illisible donne ``404``,
        comme les autres saveurs donnent « pas de vignette » — le rapport
        retombe sur son aperçu synthétique.
        """
        try:
            result, root = _load(name)
        except (PathSecurityError, RunResultError) as exc:
            raise HTTPException(status_code=404, detail="rapport introuvable") from exc
        ref = image_ref_for(result, document_id, image_root=root)
        if ref is None:
            raise HTTPException(status_code=404, detail="document sans image")
        raw = thumbnail_bytes(ref, max_px=max_px)
        if raw is None:
            raise HTTPException(status_code=404, detail="image indisponible")
        return Response(
            content=raw,
            media_type="image/jpeg",
            # Un run est **immuable** : ses vignettes le sont aussi. Le cache
            # évite de ré-encoder la même image à chaque défilement d'une
            # galerie de milliers de cartes.
            headers={"Cache-Control": "public, max-age=86400, immutable"},
        )

    @router.get("/reports/{name}/image/{document_id}")
    def get_document_image(name: str, document_id: str) -> Response:
        """Vignette de galerie (petite)."""
        return _document_image(name, document_id, _THUMBNAIL_PX)

    @router.get("/reports/{name}/facsimile/{document_id}")
    def get_document_facsimile(
        name: str, document_id: str, large: bool = False
    ) -> Response:
        """Fac-similé de détail (plus grand) — le drill-in d'un document ;
        ``large`` : la page agrandie à l'écran."""
        return _document_image(
            name, document_id, _LARGE_PX if large else _FACSIMILE_PX
        )

    @router.post(
        "/api/reports/{name}/notes",
        status_code=201,
        dependencies=[Depends(csrf_protect)],
    )
    def add_report_note(name: str, note: NoteInput) -> dict[str, object]:
        """Une note de personne au carnet d'un run servi : la capacité de
        ``cinoc notes add`` (D-410). Refusée en mode public : un visiteur
        n'écrit pas dans le carnet d'un autre."""
        if public_mode:
            raise HTTPException(
                status_code=403, detail="carnet en lecture (mode public)."
            )
        try:
            origin = report_origin(
                resolve_report(reports_dir, name),
                deposit_dir=deposit_dir,
                uploads_dir=image_root,
            )
        except PathSecurityError as exc:
            raise HTTPException(status_code=404, detail="rapport introuvable") from exc
        try:
            written = add_note(origin, note, author_kind="person")
        except NotebookError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return written.model_dump(mode="json")

    @router.get("/reports/{name}/line/{document_id}")
    def get_line_image(
        name: str,
        document_id: str,
        view: str,
        pipeline: str,
        line: Annotated[int, Query(ge=1)],
    ) -> Response:
        """L'image d'une ligne de VT, découpée dans la page : seulement si
        l'index a vérifié que les lignes de cette unité sont celles de l'ALTO
        (D-409) — sinon ``404``, jamais une boîte devinée."""
        try:
            result, root = _load(name)
            origin = report_origin(
                resolve_report(reports_dir, name),
                deposit_dir=deposit_dir,
                uploads_dir=image_root,
            )
            box = line_box(origin, view, pipeline, document_id, line)
        except (PathSecurityError, RunResultError, ErrorIndexError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        ref = image_ref_for(result, document_id, image_root=root)
        raw = None if ref is None else crop_bytes(
            ref, (box.left, box.top, box.width, box.height), max_px=_FACSIMILE_PX
        )
        if raw is None:
            raise HTTPException(status_code=404, detail="image indisponible")
        # Pas ``immutable`` : l'index reconstruit peut ranger l'erreur ailleurs.
        return Response(
            content=raw,
            media_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=300"},
        )

    @router.get("/reports/{name}/layers/{document_id}")
    def get_layered_page(
        name: str,
        document_id: str,
        layers: Annotated[list[str], Query(min_length=1)],
        reading: Reading = "status",
        view: str | None = None,
        page: Annotated[int, Query(ge=1)] = 1,
    ) -> Response:
        """La page à calques (D-429) : les zones de l'index de structure dessinées
        sur la page, comme l'outil MCP ``page_image`` avec ``layers``."""
        try:
            result, root = _load(name)
            origin = report_origin(
                resolve_report(reports_dir, name),
                deposit_dir=deposit_dir,
                uploads_dir=image_root,
            )
            query = LayerQuery(
                layers=tuple(layers), reading=reading, view=view, page=page
            )
            ref = image_ref_for(result, document_id, image_root=root)
            drawn = (
                None
                if ref is None
                else layered_page(
                    origin, document_id, ref, query, max_px=_FACSIMILE_PX
                )
            )
        except (PathSecurityError, RunResultError, ErrorIndexError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if drawn is None:
            raise HTTPException(status_code=404, detail="image indisponible")
        # Pas ``immutable`` : l'index reconstruit peut ranger les zones autrement.
        return Response(
            content=drawn.jpeg,
            media_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=300"},
        )

    @router.get("/reports/{name}/bundle.zip")
    def get_report_bundle(name: str, lang: str = "fr") -> Response:
        """Télécharge le rapport en **bundle dossier zippé** (saveur dossier) :
        ``report.html`` + ``report-assets/`` (images réelles, hors-ligne). Rendu
        à la demande depuis le ``RunResult`` sauvé — rien de pré-écrit."""
        try:
            result, root = _load(name)
        except PathSecurityError as exc:
            raise HTTPException(status_code=404, detail="rapport introuvable") from exc
        except RunResultError as exc:
            raise HTTPException(status_code=500, detail="rapport illisible") from exc
        report_lang = "en" if lang == "en" else "fr"
        data = build_report_zip(
            result,
            render=default_report_renderer().render,
            title=f"Cinoc — {result.manifest.run_id}",
            lang=report_lang,
            image_root=root,
        )
        # ``name`` est déjà validé (resolve_report) → sûr en nom de fichier.
        return Response(
            content=data,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{name}.zip"'
            },
        )

    @router.get("/reports/{name}/alto.zip")
    def get_alto_archive(name: str) -> Response:
        """Télécharge les **exports ALTO XML** du run (un fichier par document),
        empaquetés en ZIP — la forme ré-importable dans un outil de relecture
        (eScriptorium, Transkribus). ``404`` si le run n'a produit aucun ALTO
        (concurrent sans l'option *Exporter l'ALTO*)."""
        try:
            resolve_report(reports_dir, name)
        except PathSecurityError as exc:
            raise HTTPException(status_code=404, detail="rapport introuvable") from exc
        data = alto_store.archive(name) if alto_store is not None else None
        if data is None:
            raise HTTPException(
                status_code=404, detail="aucun export ALTO pour ce run"
            )
        # ``name`` est validé (resolve_report) → sûr en nom de fichier.
        return Response(
            content=data,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{name}-alto.zip"'
            },
        )

    return router


__all__ = ["build_reports_router"]
