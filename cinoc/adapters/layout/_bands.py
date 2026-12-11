"""Une page lue **par bandes**, puis recousue (QC segmentation Q18, D-342) — couche 5.

Un modèle de document réduit l'image à ce que son entrée accepte : une page de presse
de 35 Mpx arrive à Granite Docling réduite de moitié dans chaque sens, et sa
segmentation s'y perd. La page est donc coupée en **bandes horizontales** de même
hauteur, assez nombreuses pour que chacune tienne dans ``band_pixels`` ; chaque bande
est lue seule, et les mises en page sont remises dans le repère de la page.

**La couture.** Une coupe traverse les colonnes : un bloc coupé revient en deux
morceaux. Deux régions de bandes voisines n'en font qu'une quand elles sont de même
type, touchent la coupe à :data:`SEAM_TOLERANCE` de la hauteur de page près (une ligne
coupée en deux peut manquer de chaque côté) et partagent au moins la moitié de la
**plus large** des deux largeurs : la même colonne, jamais un titre et la colonne qu'il
surmonte. Leur région est l'union des deux boîtes, leurs lignes se suivent.

Deux limites, dites ici parce qu'aucune mesure ne les montrerait : l'ordre de lecture
est celui des bandes (le haut de toutes les colonnes, puis leur suite), et la ligne de
texte que la coupe traverse est mal lue par le segmenteur. Un lecteur de bloc, qui relit
la boîte recousue dans l'image d'origine, ne souffre pas de la seconde.
"""

from __future__ import annotations

from collections.abc import Sequence

from cinoc.domain.layout import BBox, CanonicalLayout, Geometry, LayoutPage, Region

#: Écart toléré entre une région et la coupe, en part de la hauteur de page (un pour
#: cent : une à deux lignes d'une page de presse).
SEAM_TOLERANCE = 100


def band_edges(width: int, height: int, band_pixels: int) -> tuple[int, ...]:
    """Les ordonnées des coupes, bords compris : ``(0, …, height)``. ``band_pixels``
    nul : la page d'un seul tenant."""
    count = 1
    if band_pixels > 0:
        count = min(height, max(1, -(-width * height // band_pixels)))
    return tuple(k * height // count for k in range(count + 1))


def _shifted(region: Region, top: int) -> Region:
    box = region.geometry.bbox if region.geometry else None
    if box is None:
        return region
    moved = BBox(x=box.x, y=box.y + top, width=box.width, height=box.height)
    return region.model_copy(update={"geometry": Geometry(bbox=moved)})


def _same_column(a: BBox, b: BBox) -> bool:
    shared = min(a.x + a.width, b.x + b.width) - max(a.x, b.x)
    return 2 * shared >= max(a.width, b.width)


def _joined(above: Region, below: Region, seam: int, slack: int) -> Region | None:
    """La région que ``above`` et ``below`` forment de part et d'autre de la coupe,
    ou ``None`` si ce sont deux régions."""
    a = above.geometry.bbox if above.geometry else None
    b = below.geometry.bbox if below.geometry else None
    if a is None or b is None or above.region_type != below.region_type:
        return None
    if a.y + a.height < seam - slack or b.y > seam + slack or not _same_column(a, b):
        return None
    x, right = min(a.x, b.x), max(a.x + a.width, b.x + b.width)
    bottom = max(a.y + a.height, b.y + b.height)
    box = BBox(x=x, y=a.y, width=right - x, height=bottom - a.y)
    return above.model_copy(
        update={"geometry": Geometry(bbox=box), "lines": above.lines + below.lines}
    )


def stitch(
    bands: Sequence[LayoutPage], edges: Sequence[int], width: int
) -> CanonicalLayout:
    """Les bandes (chacune dans son repère, de ``edges[k]`` à ``edges[k + 1]``) → la
    page (voir le module). Les régions sont renumérotées dans l'ordre des bandes."""
    height = edges[-1]
    slack = height // SEAM_TOLERANCE
    regions: list[Region] = []
    previous: list[int] = []  # rangs, dans ``regions``, de la bande du dessus
    for band, seam in zip(bands, edges, strict=False):
        current: list[int] = []
        free = set(previous)
        for region in band.regions:
            moved = _shifted(region, seam)
            for rank in sorted(free):
                if (whole := _joined(regions[rank], moved, seam, slack)) is not None:
                    regions[rank] = whole
                    free.discard(rank)
                    current.append(rank)
                    break
            else:
                current.append(len(regions))
                regions.append(moved)
        previous = current
    named = tuple(
        region.model_copy(update={"id": f"e{k}"}) for k, region in enumerate(regions, 1)
    )
    page = LayoutPage(
        width=width,
        height=height,
        regions=named,
        reading_order=tuple(region.id for region in named),
    )
    return CanonicalLayout(pages=(page,))


__all__ = ["SEAM_TOLERANCE", "band_edges", "stitch"]
