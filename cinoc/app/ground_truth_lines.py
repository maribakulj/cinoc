"""Les lignes d'une vérité terrain en mise en page, avec leur boîte (couche 6).

Ce qu'il faut pour dessiner une occurrence sur l'image : la ligne ``k`` du texte
de VT et sa boîte sur la page. Une VT ALTO ou PAGE les porte ; ce module les lit
**dans l'ordre même** où ``layout_text`` met les lignes bout à bout
(``text_lines``), et ne rend rien plutôt qu'une géométrie approchée : une page
sans dimensions, plusieurs pages, une ligne sans boîte, et il n'y a pas de
lignes sur l'image. L'index (``app/error_index``) vérifie en plus, unité par
unité, que ce texte est **exactement** celui que la vue a noté avant son profil
— sans quoi la ligne ``k`` du texte noté ne serait pas la ligne ``k`` de l'ALTO.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.documents import DocumentRef
from cinoc.domain.layout import CanonicalLayout
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.representations import load_representation
from cinoc.formats._geometry import Box, geometry_box
from cinoc.formats.layout_text import text_lines

logger = logging.getLogger(__name__)

#: Les vérités terrain qui portent une mise en page.
_LAYOUT_TYPES = (ArtifactType.LAYOUT, ArtifactType.ALTO_XML, ArtifactType.PAGE_XML)


@dataclass(frozen=True)
class GroundTruthLines:
    """Une page de VT : ses dimensions, la boîte ``(x0, y0, x1, y1)`` de chaque
    ligne non vide dans l'ordre du texte, et ce texte (lignes jointes par
    ``\\n``)."""

    width: int
    height: int
    boxes: tuple[Box, ...]
    text: str


def ground_truth_lines(document: DocumentRef) -> GroundTruthLines | None:
    """Les lignes de la VT en mise en page de ``document``, ou ``None``."""
    truth = next(
        (gt for gt in document.ground_truths if gt.type in _LAYOUT_TYPES), None
    )
    if truth is None:
        return None
    try:
        layout = load_representation(truth.uri, ArtifactType.LAYOUT)
    except EvaluationError as exc:
        logger.warning("[ground_truth_lines] VT illisible (%s) : %s", document.id, exc)
        return None
    if not isinstance(layout, CanonicalLayout) or len(layout.pages) != 1:
        return None
    page = layout.pages[0]
    if not page.width or not page.height:
        return None
    lines = text_lines(layout)
    boxes = tuple(geometry_box(line.geometry) for line in lines)
    if not lines or any(box is None for box in boxes):
        return None
    return GroundTruthLines(
        width=page.width,
        height=page.height,
        boxes=tuple(box for box in boxes if box is not None),
        text="\n".join(line.text for line in lines),
    )


__all__ = ["GroundTruthLines", "ground_truth_lines"]
