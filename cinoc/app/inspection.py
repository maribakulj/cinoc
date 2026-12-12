"""Regarder des découpages de page **sans vérité terrain** (D-419) — couche 6.

Avant de constituer une vérité terrain, ou devant une page qui n'en aura jamais, la
première question est visuelle : les zones tombent-elles sur les blocs ? Ce module
réunit un dossier d'images et un ou plusieurs dossiers de découpages — ceux
qu'écrivent ``cinoc hybrid --segment-only`` (``<doc>.layout.json``) et ``cinoc
hybrid``, ou tout ALTO ou PAGE posé sous le nom de l'image — pour les dessiner. Rien
n'est noté, rien n'est apparié : aucun chiffre de qualité n'en sort.

Un découpage absent, illisible ou aux proportions d'une autre image est **dit**, page
par page (:class:`InspectionNote`), comme les zones qu'il donne sans position, donc
impossibles à dessiner : ce qui manque à l'écran ne doit pas passer pour ce que le
segmenteur n'a pas trouvé.

Une inspection **s'enregistre** (``cinoc inspect --json``, D-422) comme un run
s'enregistre en ``RunResult`` : ce qui est dessiné, sans les octets des images. Le
serveur la sert sous ``<rapports>/inspections/`` et une personne y juge chaque
découpage dans le carnet de revue (``app.notebook``), lié à ce fichier par son
empreinte : un découpage refait, l'avis se dit d'une autre inspection.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from cinoc.adapters.images import image_size
from cinoc.app.transcription import corpus_from_images
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.errors import CinocError
from cinoc.domain.layout import CanonicalLayout, LayoutPage
from cinoc.evaluation.layout_views import TRUTH, unscored_page
from cinoc.evaluation.qc_payloads import LayoutPageView
from cinoc.evaluation.regions import (
    frames_agree,
    is_separator,
    localized_regions,
)
from cinoc.evaluation.representations import load_representation

#: Les noms sous lesquels un découpage se cherche, dans l'ordre.
LAYOUT_SUFFIXES = (".layout.json", ".page.xml", ".alto.xml", ".xml")


class InspectionError(CinocError):
    """Demande inutilisable : aucun découpage, nom en double ou réservé, dossier
    introuvable."""


class InspectionNote(BaseModel):
    """Ce qu'un découpage ne montre pas sur une page, et pourquoi."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document: str
    view: str
    detail: str


class Inspection(BaseModel):
    """Les pages à dessiner, leurs images (chemins), et ce qu'elles ne montrent pas.

    ``kind`` distingue le fichier d'un ``RunResult`` : le carnet de revue en note
    l'un ou l'autre."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["inspection"] = "inspection"
    title: str = Field(min_length=1, max_length=256)
    pages: tuple[LayoutPageView, ...]
    images: dict[str, str]
    notes: tuple[InspectionNote, ...] = ()

    @property
    def views(self) -> tuple[str, ...]:
        """Les découpages montrés, dans l'ordre demandé."""
        names = (layer.name for page in self.pages for layer in page.layers)
        return tuple(dict.fromkeys(names))


def inspect_layouts(
    images: str | Path, views: Sequence[tuple[str, str | Path]], *, title: str
) -> Inspection:
    """Réunit les images de ``images`` et les découpages ``(nom, dossier)``."""
    if not views:
        raise InspectionError("aucun découpage à montrer.")
    names = [name for name, _ in views]
    if len(set(names)) != len(names):
        raise InspectionError(f"deux découpages portent le même nom : {names}.")
    if TRUTH in names:
        raise InspectionError(f"{TRUTH!r} est un nom réservé à la vérité terrain.")
    for name, folder in views:
        if not Path(folder).is_dir():
            raise InspectionError(f"{name} : dossier introuvable ({folder}).")
    pages: list[LayoutPageView] = []
    found: dict[str, str] = {}
    notes: list[InspectionNote] = []
    for document in corpus_from_images(images).documents:
        image = Path(document.image_uri or "")
        found[document.id] = str(image)
        layers: list[tuple[str, LayoutPage]] = []
        for name, folder in views:
            read = _read(Path(folder), (document.id, image.stem), image)
            if isinstance(read, str):
                notes.append(
                    InspectionNote(
                        document=document.id,
                        view=name,
                        detail=f"découpage absent — {read}",
                    )
                )
                continue
            layers.append((name, read))
            if unplaced := _unplaced(read):
                notes.append(
                    InspectionNote(
                        document=document.id,
                        view=name,
                        detail=f"{unplaced} zone(s) sans position, non dessinée(s)",
                    )
                )
        pages.append(unscored_page(document.id, layers))
    return Inspection(title=title, pages=tuple(pages), images=found, notes=tuple(notes))


_MARK = b'"kind": "inspection"'


def save_inspection(inspection: Inspection, path: Path) -> None:
    """Écrit ``inspection`` en JSON. Mêmes découpages, mêmes octets."""
    path.write_text(inspection.model_dump_json(indent=1), encoding="utf-8")


def load_inspection(path: Path) -> Inspection | None:
    """L'inspection de ``path`` ; ``None`` si le fichier n'en est pas une (un
    ``RunResult``) ; :class:`InspectionError` s'il s'en dit une et ne se lit pas."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise InspectionError(f"inspection illisible : {exc}.") from exc
    # ``kind`` est le premier champ écrit par :func:`save_inspection` : le reconnaître
    # au début du fichier évite de décoder deux fois un ``RunResult`` de plusieurs Mo.
    if _MARK not in raw[:64]:
        return None
    try:
        return Inspection.model_validate_json(raw)
    except ValidationError as exc:
        raise InspectionError(f"{path.name} : inspection invalide — {exc}") from exc


def _unplaced(page: LayoutPage) -> int:
    """Les zones de ``page`` que le dessin ne peut pas placer (hors séparateurs)."""
    zones = [r for r in page.leaf_regions() if not is_separator(r.region_type)]
    return len(zones) - len(localized_regions(page))


def _read(folder: Path, stems: tuple[str, str], image: Path) -> LayoutPage | str:
    """La page lue dans ``folder``, ou le motif de son absence."""
    path = next(
        (
            candidate
            for stem in stems
            for suffix in LAYOUT_SUFFIXES
            if (candidate := folder / f"{stem}{suffix}").is_file()
        ),
        None,
    )
    if path is None:
        return "aucun fichier"
    try:
        layout = load_representation(str(path), ArtifactType.LAYOUT)
    except CinocError as exc:
        return f"illisible : {exc}"
    if not isinstance(layout, CanonicalLayout) or len(layout.pages) != 1:
        return f"une page attendue ({path.name})"
    page = layout.pages[0]
    if not page.width or not page.height or page.width < 1 or page.height < 1:
        return f"page sans dimensions ({path.name})"
    size = image_size(image)
    if size is not None and not frames_agree(size, (page.width, page.height)):
        return (
            f"proportions {page.width}×{page.height}, image {size[0]}×{size[1]} : "
            "les zones tomberaient à côté"
        )
    return page


__all__ = [
    "LAYOUT_SUFFIXES",
    "Inspection",
    "InspectionError",
    "InspectionNote",
    "inspect_layouts",
    "load_inspection",
    "save_inspection",
]
