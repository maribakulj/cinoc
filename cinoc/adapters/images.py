"""Vignettes du rapport : image → dérivé JPEG redimensionné (couche 5, adapter).

Le redimensionnement utilise **Pillow** (interdit en ``reports`` — couche 7) ; il
vit donc ici. Deux saveurs partagent le **même cœur** ``_render_jpeg`` :

- ``thumbnail_data_uri`` → **data-URI** embarqué dans le HTML (saveur fichier
  unique) ; les octets ne touchent jamais le ``RunResult``.
- ``thumbnail_to_file`` → écrit le dérivé dans un dossier d'assets et renvoie un
  **href relatif** (saveur dossier : HTML léger à liens relatifs).

**Dégradé gracieux** : si Pillow n'est pas installé (extra ``[images]``), si le
fichier manque ou est illisible → ``None`` (le rapport retombe sur l'aperçu
synthétique). Aucune exception large.
"""

from __future__ import annotations

import base64
import io
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path

logger = logging.getLogger(__name__)


def thumbnail_bytes(source: str | Path, *, max_px: int = 280) -> bytes | None:
    """Octets JPEG d'une image locale redimensionnée ; ``None`` si indisponible.

    Cœur partagé des **trois** saveurs — data-URI (fichier unique), fichier
    (dossier) et **servie** (le web renvoie ces octets tels quels) : redimensionne
    pour que le
    plus grand côté ≤ ``max_px`` (jamais agrandi), convertit en RGB, encode JPEG.
    ``None`` (avec ``logger.warning``) si Pillow absent, fichier introuvable, ou
    image illisible — le rendu reste fonctionnel (aperçu synthétique)."""
    path = Path(source)
    if not path.is_file():
        return None
    try:
        from PIL import Image, UnidentifiedImageError
    except ImportError as exc:
        _warn_no_pillow(str(exc))
        return None
    try:
        with Image.open(path) as opened:
            rgb = opened.convert("RGB")
            rgb.thumbnail((max_px, max_px))
            buffer = io.BytesIO()
            rgb.save(buffer, format="JPEG", quality=82, optimize=True)
    except (UnidentifiedImageError, OSError) as exc:
        logger.warning("[images] image illisible %s : %s — vignette omise.", path, exc)
        return None
    return buffer.getvalue()


def crop_bytes(
    source: str | Path,
    box: tuple[float, float, float, float],
    *,
    max_px: int,
    margin: float = 0.005,
) -> bytes | None:
    """Octets JPEG d'une **partie** d'une image locale : ``box`` = ``(gauche,
    haut, largeur, hauteur)`` en fractions de l'image (0 → 1), élargie de
    ``margin`` et bornée à l'image ; le plus grand côté ramené à ``max_px``.
    ``None`` (avec ``logger.warning``) aux mêmes cas que :func:`thumbnail_bytes`
    — l'image de ligne d'une occurrence (D-409)."""
    path = Path(source)
    if not path.is_file():
        return None
    try:
        from PIL import Image, UnidentifiedImageError
    except ImportError as exc:
        _warn_no_pillow(str(exc))
        return None
    left, top, width, height = box
    try:
        with Image.open(path) as opened:
            w, h = opened.size
            area = (
                max(0, round((left - margin) * w)),
                max(0, round((top - margin) * h)),
                min(w, round((left + width + margin) * w)),
                min(h, round((top + height + margin) * h)),
            )
            if area[2] <= area[0] or area[3] <= area[1]:
                return None
            part = opened.crop(area).convert("RGB")
            part.thumbnail((max_px, max_px))
            buffer = io.BytesIO()
            part.save(buffer, format="JPEG", quality=85, optimize=True)
    except (UnidentifiedImageError, OSError) as exc:
        logger.warning("[images] image illisible %s : %s — ligne omise.", path, exc)
        return None
    return buffer.getvalue()


@dataclass(frozen=True)
class DrawnBox:
    """Une boîte à dessiner : ``(gauche, haut, droite, bas)`` en fractions de
    l'image (0 → 1), sa couleur (``#rrggbb``), remplie légèrement ou non, l'épaisseur
    de son contour, et une étiquette (un rang de lecture) ou ``None``."""

    box: tuple[float, float, float, float]
    color: str
    fill: bool = False
    width: int = 2
    label: str | None = None


def draw_boxes(
    source: str | Path, boxes: Sequence[DrawnBox], *, max_px: int
) -> bytes | None:
    """Octets JPEG de l'image ``source`` réduite (plus grand côté ≤ ``max_px``),
    ``boxes`` dessinées dessus dans l'ordre : la page à calques (D-429). ``None``
    (avec ``logger.warning``) aux mêmes cas que :func:`thumbnail_bytes`."""
    path = Path(source)
    if not path.is_file():
        return None
    try:
        from PIL import Image, ImageDraw, UnidentifiedImageError
    except ImportError as exc:
        _warn_no_pillow(str(exc))
        return None
    try:
        with Image.open(path) as opened:
            page = opened.convert("RGB")
            page.thumbnail((max_px, max_px))
            w, h = page.size
            veil = Image.new("RGBA", page.size, (0, 0, 0, 0))
            pen = ImageDraw.Draw(veil)
            for item in boxes:
                left, top, right, bottom = item.box
                area = (left * w, top * h, max(left * w, right * w - 1),
                        max(top * h, bottom * h - 1))  # fmt: skip
                rgb = tuple(int(item.color[k : k + 2], 16) for k in (1, 3, 5))
                pen.rectangle(
                    area,
                    fill=(*rgb, 64) if item.fill else None,
                    outline=(*rgb, 255),
                    width=item.width,
                )
                if item.label is not None:
                    pen.text((area[0] + 3, area[1] + 2), item.label, fill=(*rgb, 255))
            drawn = Image.alpha_composite(page.convert("RGBA"), veil).convert("RGB")
            buffer = io.BytesIO()
            drawn.save(buffer, format="JPEG", quality=85, optimize=True)
    except (UnidentifiedImageError, OSError) as exc:
        logger.warning("[images] image illisible %s : %s — calques omis.", path, exc)
        return None
    return buffer.getvalue()


@cache
def _warn_no_pillow(reason: str) -> None:
    """Une fois par processus et par motif : l'absence de Pillow tient à
    l'installation, pas à l'image — la redire à chaque vignette noyait la
    sortie (une ligne par vignette, D-306)."""
    logger.warning(
        "[images] Pillow indisponible (%s) — vignettes omises, aperçu "
        "synthétique. Installer l'extra ``[images]``.",
        reason,
    )


def image_size(source: str | Path) -> tuple[int, int] | None:
    """``(largeur, hauteur)`` d'une image locale, lues dans son **en-tête** (aucun
    décodage des pixels : un corpus de milliers de pages se contrôle vite) ;
    ``None`` (avec ``logger.warning``) si Pillow absent ou image illisible."""
    try:
        from PIL import Image, UnidentifiedImageError
    except ImportError as exc:
        _warn_no_pillow(str(exc))
        return None
    try:
        with Image.open(source) as opened:
            width, height = opened.size
    except (UnidentifiedImageError, OSError) as exc:
        logger.warning("[images] image illisible %s : %s.", source, exc)
        return None
    return width, height


def thumbnail_data_uri(source: str | Path, *, max_px: int = 280) -> str | None:
    """Vignette JPEG **data-URI** d'une image locale ; ``None`` si indisponible.

    Saveur fichier unique : les octets sont inlinés dans le HTML. ``None`` si le
    dérivé n'a pu être produit (Pillow absent, fichier manquant/illisible)."""
    raw = thumbnail_bytes(source, max_px=max_px)
    if raw is None:
        return None
    payload = base64.b64encode(raw).decode("ascii")
    return f"data:image/jpeg;base64,{payload}"


def thumbnail_to_file(
    source: str | Path, dest_dir: str | Path, stem: str, *, max_px: int = 280
) -> str | None:
    """Écrit la vignette JPEG dans ``dest_dir/<stem>.jpg`` ; renvoie un href relatif.

    Saveur dossier : le dérivé est **un fichier sur disque** (pas inliné), le HTML
    n'en porte qu'une **référence relative**. L'href renvoyé est relatif au
    **parent** de ``dest_dir`` (``f"{dest_dir.name}/{stem}.jpg"``, séparateur ``/``
    portable) : l'appelant garantit que le HTML est un voisin de ``dest_dir`` (cf.
    ``app.report_images.write_report_bundle``). ``None`` si le dérivé n'a pu être
    produit (dégradé gracieux, aucun fichier écrit, aucun dossier créé)."""
    raw = thumbnail_bytes(source, max_px=max_px)
    if raw is None:
        return None
    folder = Path(dest_dir)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{stem}.jpg").write_bytes(raw)
    return f"{folder.name}/{stem}.jpg"


def iiif_derivative(
    source: str | Path, dest_path: str | Path, *, width: int
) -> tuple[int, int] | None:
    """Écrit un dérivé JPEG de **largeur exacte** ``width`` (jamais agrandi) à
    ``dest_path`` ; renvoie ``(largeur, hauteur)`` réels, ou ``None`` (dégradé).

    Variante **largeur-fixe** de ``_render_jpeg`` (qui borne le plus grand côté) :
    une taille IIIF Image API ``full/{w},/`` exige une largeur exacte, pas un
    cadrage. Convertit en RGB, ré-échantillonne (Lanczos), crée les dossiers
    parents. ``None`` (avec ``logger.warning``) si Pillow absent, fichier
    introuvable ou image illisible — l'outil appelant décide d'échouer ou non."""
    path = Path(source)
    if not path.is_file():
        logger.warning("[images] image introuvable %s — dérivé IIIF omis.", path)
        return None
    try:
        from PIL import Image, UnidentifiedImageError
    except ImportError as exc:
        logger.warning(
            "[images] Pillow indisponible (%s) — dérivé IIIF omis. Extra ``[images]``.",
            exc,
        )
        return None
    try:
        with Image.open(path) as opened:
            rgb = opened.convert("RGB")
            orig_w, orig_h = rgb.size
            target_w = min(width, orig_w)  # jamais agrandi
            target_h = max(1, round(orig_h * target_w / orig_w))
            resized = rgb.resize((target_w, target_h), Image.Resampling.LANCZOS)
            dest = Path(dest_path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            resized.save(dest, format="JPEG", quality=82, optimize=True)
    except (UnidentifiedImageError, OSError) as exc:
        logger.warning(
            "[images] image illisible %s : %s — dérivé IIIF omis.", path, exc
        )
        return None
    return (target_w, target_h)


__all__ = [
    "DrawnBox",
    "draw_boxes",
    "iiif_derivative",
    "crop_bytes",
    "image_size",
    "thumbnail_bytes",
    "thumbnail_data_uri",
    "thumbnail_to_file",
]
