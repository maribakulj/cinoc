"""Fan-out **par ligne** — reconnaître les lignes d'une segmentation donnée sans la
toucher (QC segmentation, Q6, D-321) — couche 4.

Une étape ``fanout`` déclarée ``fanout_unit: line`` reçoit un ``LAYOUT`` **à lignes**
(l'ALTO Gallica, la VT…) et l'image de la page. Chaque ligne localisée est découpée
(``cropper``, couche 5) et reconnue **seule** ; son texte est **regreffé** à sa place :
mêmes régions, mêmes lignes, mêmes identifiants, même géométrie, même ordre de
lecture. C'est la chaîne « lignes figées » : à reconnaisseur constant, la différence
de CER avec une autre segmentation est ce que coûte la segmentation.

- Le texte d'origine d'une ligne **n'est jamais gardé** : une ligne qu'on ne peut pas
  reconnaître (sans géométrie, ou en échec) sort **vide** et l'étape se déclare
  **partielle** (``StepOutput.partial``) — garder le texte Gallica ferait passer la
  lecture d'un autre moteur pour celle-ci.
- Les **mots** d'origine sont retirés : leur texte et leurs boîtes décrivaient l'ancien
  texte.
- Un reconnaisseur qui rend plusieurs lignes pour une ligne voit ses parties jointes
  par une espace : le contrat de l'étape est la ligne de la segmentation donnée.

Comme le fan-out par région, une seule image de page : une mise en page de plusieurs
pages est refusée avant le premier appel.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path

from cinoc.domain.artifacts import Artifact, ArtifactType, compute_content_hash
from cinoc.domain.errors import AdapterStepError, EngineUnavailableError
from cinoc.domain.layout import CanonicalLayout, Geometry, LayoutPage, Line, Region
from cinoc.domain.usage import ResourceUsage
from cinoc.pipeline.fanout import RegionCropper
from cinoc.pipeline.protocols import Module, ParamValue
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import RunContext, StepOutput, combine_served, resolve_served

logger = logging.getLogger(__name__)

#: Joint l'identifiant de région et celui de ligne (``NCName`` : pas de ``:``, D-273).
_SEPARATOR = "."

#: Lignes nommées au plus dans le motif d'une étape partielle.
_LOST_SHOWN = 3


class _Run:
    """Un fan-out : ce qu'il lit, et ce qui remonte à l'étape."""

    def __init__(
        self,
        page_image: Artifact,
        recognizer: Module,
        context: RunContext,
        control: RunControl,
        params: Mapping[str, ParamValue],
        cropper: RegionCropper | None,
    ) -> None:
        self.page_image = page_image
        self.recognizer = recognizer
        self.context = context
        self.control = control
        self.params = params
        self.cropper = cropper
        self.usage = ResourceUsage()
        self.lost: list[str] = []
        self.truncations: list[str] = []
        self.served: list[tuple[str, ...] | None] = []


def _relative_box(
    geometry: Geometry | None, page: LayoutPage
) -> tuple[float, float, float, float] | None:
    """Boîte de la ligne en coordonnées relatives ``[0, 1]`` (unités neutralisées)."""
    if geometry is None or not page.width or not page.height:
        return None
    if geometry.bbox is not None:
        b = geometry.bbox
        x0, y0, x1, y1 = b.x, b.y, b.x + b.width, b.y + b.height
    elif geometry.polygon:
        xs = [p[0] for p in geometry.polygon]
        ys = [p[1] for p in geometry.polygon]
        x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    else:
        return None
    if x1 <= x0 or y1 <= y0:
        return None
    w, h = page.width, page.height
    return (x0 / w, y0 / h, x1 / w, y1 / h)


def _line_image(
    key: str,
    box: tuple[float, float, float, float],
    page_image: Artifact,
    context: RunContext,
    cropper: RegionCropper | None,
) -> Artifact:
    """Découpe réelle si ``cropper`` ; sinon l'image entière, ``region_id`` = la ligne
    (donnée précalculée figée par ligne, aucun pixel lu)."""
    if cropper is not None:
        return cropper(page_image, box, key, context)
    return page_image.model_copy(
        update={
            "id": f"{page_image.id}:{key}",
            "region_id": key,
            "produced_by_step": None,
            "provenance": None,
        }
    )


def _read_line(output: StepOutput) -> str:
    artifact = output.artifacts.get(ArtifactType.RAW_TEXT)
    if artifact is None or artifact.uri is None:
        raise AdapterStepError("fanout ligne : reconnaissance sans RAW_TEXT.")
    try:
        text = Path(artifact.uri).read_text(encoding="utf-8")
    except OSError as exc:
        raise AdapterStepError(f"fanout ligne : texte illisible : {exc}") from exc
    return " ".join(part.strip() for part in text.splitlines() if part.strip())


def _fill_line(
    line: Line, region: Region, rank: int, page: LayoutPage, run: _Run
) -> Line:
    run.control.raise_if_cancelled()
    key = f"{region.id}{_SEPARATOR}{line.id or f'l{rank}'}"
    blank = line.model_copy(update={"text": "", "words": ()})
    box = _relative_box(line.geometry, page)
    if box is None:
        run.lost.append(f"ligne {key!r} : sans géométrie, non découpable")
        return blank
    try:
        image = _line_image(key, box, run.page_image, run.context, run.cropper)
        output = run.recognizer.execute(
            {ArtifactType.IMAGE: image}, dict(run.params), run.context, run.control
        )
        text = _read_line(output)
    except EngineUnavailableError:
        raise
    except AdapterStepError as exc:
        logger.warning("[fanout ligne] %r non reconnue : %s", key, exc)
        run.lost.append(f"ligne {key!r} : {exc}")
        if exc.billed is not None:
            run.usage = run.usage.merged_with(exc.billed)
        return blank
    if output.truncation is not None:
        run.truncations.append(f"ligne {key!r} : {output.truncation}")
    run.served.append(resolve_served(output.served_models, output.usage))
    if output.usage is not None:
        run.usage = run.usage.merged_with(output.usage)
    return blank.model_copy(update={"text": text})


def _fill_region(region: Region, page: LayoutPage, run: _Run) -> Region:
    lines = tuple(
        _fill_line(line, region, rank, page, run)
        for rank, line in enumerate(region.lines, start=1)
    )
    children = tuple(_fill_region(child, page, run) for child in region.regions)
    return region.model_copy(update={"lines": lines, "regions": children})


def _lost_summary(lost: list[str]) -> str | None:
    if not lost:
        return None
    shown = " ; ".join(lost[:_LOST_SHOWN])
    more = f" (+{len(lost) - _LOST_SHOWN})" if len(lost) > _LOST_SHOWN else ""
    return f"{len(lost)} ligne(s) perdue(s) — {shown}{more}"


def execute_line_fanout(
    *,
    layout_artifact: Artifact,
    page_image: Artifact,
    recognizer: Module,
    context: RunContext,
    control: RunControl,
    params: Mapping[str, ParamValue] | None = None,
    cropper: RegionCropper | None = None,
) -> StepOutput:
    """Étage « lignes figées » pour l'exécuteur déclaratif (voir le module) : charge
    le ``LAYOUT``, reconnaît ligne par ligne, persiste le ``LAYOUT`` regreffé."""
    if layout_artifact.uri is None:
        raise AdapterStepError("fanout ligne : artefact LAYOUT d'entrée sans URI.")
    try:
        layout = CanonicalLayout.model_validate_json(
            Path(layout_artifact.uri).read_bytes()
        )
    except (OSError, ValueError) as exc:
        raise AdapterStepError(
            f"fanout ligne : LAYOUT d'entrée illisible : {exc}"
        ) from exc
    if len(layout.pages) > 1:
        raise AdapterStepError(
            f"fanout ligne : une mise en page de {len(layout.pages)} pages et une "
            "seule image de page — une image par page est requise (non géré)."
        )
    run = _Run(
        page_image,
        recognizer,
        context,
        control,
        dict(params) if params is not None else {},
        cropper,
    )
    pages = tuple(
        page.model_copy(
            update={
                "regions": tuple(
                    _fill_region(region, page, run) for region in page.regions
                )
            }
        )
        for page in layout.pages
    )
    filled = layout.model_copy(update={"pages": pages})
    payload = filled.model_dump_json().encode("utf-8")
    out_dir = (
        Path(context.workspace_uri)
        if context.workspace_uri
        else Path(layout_artifact.uri).parent
    )
    out_path = out_dir / f"{context.document_id.replace('/', '_')}.lines.layout.json"
    out_path.write_bytes(payload)
    return StepOutput(
        artifacts={
            ArtifactType.LAYOUT: Artifact(
                id=f"{context.document_id}:fanout_lines:layout",
                document_id=context.document_id,
                type=ArtifactType.LAYOUT,
                uri=str(out_path),
                content_hash=compute_content_hash(payload),
            )
        },
        usage=run.usage,
        truncation="; ".join(run.truncations) or None,
        served_models=combine_served(run.served),
        partial=_lost_summary(run.lost),
    )


__all__ = ["execute_line_fanout"]
