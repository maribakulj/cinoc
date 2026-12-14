"""Les inspections servies (couche 8) : des découpages à juger à l'œil (D-422).

Une inspection enregistrée par ``cinoc inspect --json`` et posée sous
``<rapports>/inspections/`` est servie comme un rapport : le même rendu que le
fichier autonome (``reports.inspection``), les images servies au lieu d'être
inlinées, et sous chaque page l'avis du carnet sur chaque découpage, avec de quoi
en donner un. Transport mince : les règles sont celles de ``app.notebook`` (un
découpage n'est validé que par une personne), lues ici sans être refaites.

- ``GET /inspections/{name}`` : la page ;
- ``GET /inspections/{name}/image/{document_id}`` : l'image d'une page, cherchée
  par son identifiant dans l'inspection, jamais par un chemin reçu ;
- ``POST /api/inspections/{name}/notes`` (CSRF) : un avis de personne, la capacité
  de ``cinoc notes add``. Refusé en mode public.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, Response

from cinoc.adapters.images import thumbnail_bytes
from cinoc.app.inspection import Inspection, InspectionError, load_inspection
from cinoc.app.notebook import Note, NotebookError, NoteInput, add_note, list_notes
from cinoc.app.security import PathSecurityError
from cinoc.interfaces.web.catalog import resolve_report
from cinoc.interfaces.web.i18n import normalize_lang
from cinoc.interfaces.web.security.csrf import csrf_protect
from cinoc.reports.inspection import Review, Said, render_inspection

#: Plus grand côté d'une image servie : celui du fichier autonome (``cinoc inspect``).
IMAGE_PX = 2400
#: Le sous-dossier des rapports où se posent les inspections.
INSPECTIONS = "inspections"


def latest_said(notes: tuple[Note, ...]) -> dict[tuple[str, str], Said]:
    """Le dernier avis de chaque ``(page, découpage)``, et le nombre des précédents."""
    by_pair: dict[tuple[str, str], list[Note]] = {}
    for note in notes:
        if note.view is not None and note.answers is None:
            by_pair.setdefault((note.document, note.view), []).append(note)
    return {
        pair: Said(
            status=last.status,
            author=last.author,
            at=last.at,
            text=last.text,
            stale=last.stale,
            earlier=len(said) - 1,
            agent=last.author_kind == "agent",
        )
        for pair, said in by_pair.items()
        for last in (said[-1],)
    }


def build_inspections_router(
    inspections_dir: Path, *, public_mode: bool = False
) -> APIRouter:
    """Construit le routeur des inspections (monté par ``create_app``)."""
    router = APIRouter()

    def _load(name: str) -> tuple[Path, Inspection]:
        try:
            path = resolve_report(inspections_dir, name)
            inspection = load_inspection(path)
        except (PathSecurityError, InspectionError) as exc:
            raise HTTPException(404, detail="inspection introuvable") from exc
        if inspection is None:
            raise HTTPException(404, detail="inspection introuvable")
        return path, inspection

    @router.get("/inspections/{name}", response_class=HTMLResponse)
    def get_inspection(name: str, lang: str = "fr") -> str:
        path, inspection = _load(name)
        base = f"/inspections/{quote(name, safe='')}"
        review = Review(
            endpoint=None if public_mode else f"/api{base}/notes",
            said=latest_said(list_notes(path)),
        )
        return render_inspection(
            inspection.pages,
            images={
                doc: f"{base}/image/{quote(doc, safe='')}" for doc in inspection.images
            },
            notes=[(n.document, n.view, n.detail) for n in inspection.notes],
            title=inspection.title,
            lang=normalize_lang(lang),
            review=review,
            scripts=() if public_mode else ("/static/js/notebook.js",),
        )

    @router.get("/inspections/{name}/image/{document_id}")
    def get_inspection_image(name: str, document_id: str) -> Response:
        _, inspection = _load(name)
        source = inspection.images.get(document_id)
        raw = None if source is None else thumbnail_bytes(source, max_px=IMAGE_PX)
        if raw is None:
            raise HTTPException(404, detail="image indisponible")
        return Response(
            content=raw,
            media_type="image/jpeg",
            headers={"Cache-Control": "private, max-age=3600"},
        )

    @router.post(
        "/api/inspections/{name}/notes",
        status_code=201,
        dependencies=[Depends(csrf_protect)],
    )
    def add_inspection_note(name: str, note: NoteInput) -> dict[str, object]:
        """Un avis de personne sur un découpage : la capacité de ``cinoc notes
        add``. Refusé en mode public : un visiteur n'écrit pas dans le carnet."""
        if public_mode:
            raise HTTPException(403, detail="carnet en lecture (mode public).")
        path, _ = _load(name)
        try:
            written = add_note(path, note, author_kind="person")
        except NotebookError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return written.model_dump(mode="json")

    return router


__all__ = ["IMAGE_PX", "INSPECTIONS", "build_inspections_router", "latest_said"]
