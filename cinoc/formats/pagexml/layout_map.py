"""Mapper ``PageDocument → CanonicalLayout`` — pont format PAGE ↔ modèle neutre.

Pendant de ``alto_to_layout`` pour PAGE XML (PRImA). Différences de convention
projetées vers le même vocabulaire neutre :

- géométrie en **polygones** (``Coords``) → ``Geometry.polygon`` (pas de bbox PAGE) ;
- lignes **et mots** (``<Word>`` → ``Word`` : texte, polygone, confiance) ;
- **ordre de lecture en arbre** (``ReadingOrder``) → ``reading_order`` : la suite
  racine ordonnée, ses groupes (``OrderedGroup``/``UnorderedGroup``) en
  ``OrderGroup`` ; une racine ``OrderedGroup`` se met à plat, une racine
  ``UnorderedGroup`` devient un seul ``OrderGroup(ordered=False)`` ;
- une page **sans** ``ReadingOrder`` n'a **aucun** ordre (``reading_order = ()``) :
  l'ordre des éléments du fichier n'en écrit pas un ;
- régions non-texte (``ImageRegion``…) → ``Region`` sans lignes, ``region_type``
  reprenant le type PAGE, à défaut le nom d'élément PRImA.

Les ``id`` de région absents sont synthétisés (``region_<n>``) comme côté ALTO.

Les lignes d'une région gardent **l'ordre du fichier** : c'est la vérité terrain
qui le dit, la lecture ne le réinterprète pas. Mais une région dont une ligne
est **entièrement au-dessus** de la précédente est signalée (un avertissement
par page) : sur la presse BnF, ce désordre faisait l'essentiel du CER mesuré, et
rien ne le disait (D-314).

Dans l'autre sens (``layout_to_page``), PAGE est **en pixels** : un layout dans
une autre unité (``mm10`` d'un ALTO BNL) est refusé — le convertir demanderait
une résolution qu'ALTO ne porte pas, et l'écrire tel quel serait faux.
"""

from __future__ import annotations

import logging

from cinoc.domain.layout import (
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    OrderGroup,
    Region,
    Word,
)
from cinoc.formats._geometry import Point, geometry_box
from cinoc.formats._region_ids import RegionIds
from cinoc.formats.pagexml.types import (
    PageDocument,
    PageGenericRegion,
    PagePage,
    PageRegion,
    PageTextLine,
    PageTextRegion,
    PageWord,
    ReadingOrderGroup,
    ReadingOrderNode,
    ReadingOrderRef,
)
from cinoc.formats.pagexml.writer import REGION_ELEMENTS, PageWriteError

logger = logging.getLogger(__name__)

#: Type que la lecture prête à une ``TextRegion`` sans type ; non réécrit.
_TEXT = "text"

#: Labels non textuels que lit ``alto_to_layout`` (``Illustration``,
#: ``GraphicalElement``) : ils ont leur élément PAGE.
_ALTO_NON_TEXT = {"illustration": "ImageRegion", "graphical": "GraphicRegion"}


def _geometry(coords: tuple[Point, ...] | None) -> Geometry | None:
    if not coords:
        return None
    return Geometry(polygon=coords)


def _word(word: PageWord) -> Word:
    return Word(
        text=word.text, geometry=_geometry(word.coords), confidence=word.confidence
    )


def _line(line: PageTextLine) -> Line:
    return Line(
        id=line.id,
        text=line.text,
        geometry=_geometry(line.coords),
        baseline=tuple(line.baseline or ()),
        words=tuple(_word(word) for word in line.words),
        confidence=line.confidence,
    )


def _region_lines(region: PageTextRegion) -> tuple[Line, ...]:
    """Les lignes d'une région ; à défaut, celles de son propre ``TextEquiv``.

    Une région sans ``TextLine`` mais avec du texte (IMPACT, Europeana
    Newspapers) donne une ligne par ligne de son ``TextEquiv``, **sans
    géométrie** : le fichier n'en donne pas, on n'en invente pas. Son texte
    était perdu, et la vérité terrain déclarée « sans texte exploitable »
    (D-314).
    """
    if region.text_lines:
        return tuple(_line(line) for line in region.text_lines)
    return tuple(
        Line(text=part) for part in region.text.splitlines() if part.strip()
    )


def _region(region: PageRegion, counter: RegionIds) -> Region:
    rid = region.id or counter.next_id()
    if isinstance(region, PageTextRegion):
        return Region(
            id=rid,
            region_type=region.region_type or _TEXT,
            geometry=_geometry(region.coords),
            lines=_region_lines(region),
            regions=tuple(_region(child, counter) for child in region.regions),
        )
    if isinstance(region, PageGenericRegion):
        return Region(
            id=rid,
            region_type=region.region_type or region.region_name,
            geometry=_geometry(region.coords),
            regions=tuple(_region(child, counter) for child in region.regions),
        )
    raise AssertionError(f"région PAGE non gérée : {region!r}")  # pragma: no cover


def _order_member(node: ReadingOrderNode) -> str | OrderGroup:
    if isinstance(node, ReadingOrderRef):
        return node.region_ref
    return OrderGroup(
        ordered=node.ordered, members=tuple(_order_member(c) for c in node.children)
    )


def _reading_order(root: ReadingOrderGroup) -> tuple[str | OrderGroup, ...]:
    """La suite racine (toujours ordonnée) d'un ``ReadingOrder`` PAGE."""
    if not root.ordered:
        return (_order_member(root),)
    return tuple(_order_member(child) for child in root.children)


def _rises(region: Region) -> bool:
    """Une ligne de la région est-elle **entièrement au-dessus** de la
    précédente (bas de l'une avant le haut de l'autre) ? Les lignes sans
    géométrie ne comptent pas ; un chevauchement n'est pas une inversion."""
    previous_top: float | None = None
    for line in region.lines:
        box = geometry_box(line.geometry)
        if box is None:
            continue
        if previous_top is not None and box[3] < previous_top:
            return True
        previous_top = box[1]
    return False


def _rising_regions(regions: tuple[Region, ...]) -> list[str]:
    out: list[str] = []
    for region in regions:
        if _rises(region):
            out.append(region.id)
        out.extend(_rising_regions(region.regions))
    return out


def _page(page: PagePage, counter: RegionIds) -> LayoutPage:
    regions = tuple(_region(region, counter) for region in page.regions)
    if rising := _rising_regions(regions):
        logger.warning(
            "[page] %d région(s) aux lignes hors de l'ordre vertical, lues dans "
            "l'ordre du fichier : %s",
            len(rising),
            ", ".join(rising[:5]) + (" …" if len(rising) > 5 else ""),
        )
    # Sans ``ReadingOrder``, la page n'a **aucun ordre** : toutes ses régions sont
    # non nommées. Ce n'est pas l'ordre du fichier XML qui en tient lieu.
    reading_order: tuple[str | OrderGroup, ...] = ()
    if page.reading_order is not None:
        reading_order = _reading_order(page.reading_order)
    return LayoutPage(
        width=page.image_width,
        height=page.image_height,
        regions=regions,
        reading_order=reading_order,
    )


def page_to_layout(document: PageDocument) -> CanonicalLayout:
    """Projette un ``PageDocument`` parsé vers le ``CanonicalLayout`` neutre."""
    counter = RegionIds()
    return CanonicalLayout(
        pages=tuple(_page(page, counter) for page in document.pages)
    )


__all__ = ["layout_to_page", "page_to_layout"]


def _points_from_bbox(geometry: Geometry | None) -> tuple[Point, ...] | None:
    """Polygone d'une région : le polygone natif s'il existe, sinon la boîte.

    PAGE décrit des régions par un **polygone**, pas par un rectangle. Quand la
    mise en page neutre ne porte qu'une boîte — c'est le cas d'un ALTO, qui n'a
    que des rectangles — on la rend en ses quatre coins plutôt que de laisser la
    région sans coordonnées : un PAGE sans ``Coords`` n'est pas ré-importable.
    """
    if geometry is None:
        return None
    if geometry.polygon:
        return tuple(geometry.polygon)
    boite = geometry.bbox
    if boite is None:
        return None
    droite, bas = boite.x + boite.width, boite.y + boite.height
    return (
        (boite.x, boite.y),
        (droite, boite.y),
        (droite, bas),
        (boite.x, bas),
    )


def _page_word(word: Word) -> PageWord:
    return PageWord(
        coords=_points_from_bbox(word.geometry),
        text=word.text,
        confidence=word.confidence,
    )


def _page_line(line: Line) -> PageTextLine:
    return PageTextLine(
        id=line.id,
        coords=_points_from_bbox(line.geometry),
        baseline=tuple(line.baseline) if line.baseline else None,
        words=tuple(_page_word(word) for word in line.words),
        text=line.text,
        confidence=line.confidence,
    )


def _element(region: Region) -> str:
    """L'élément PAGE d'une région neutre.

    Une région qui porte des lignes est une ``TextRegion`` : aucun autre
    élément ne peut les contenir. Sinon, l'élément se lit sur le label quand il
    en désigne un sans ambiguïté — nom d'élément PRImA (ce que prête
    ``page_to_layout`` à une région non textuelle sans type) ou label non
    textuel d'ALTO. Les labels des détecteurs (``figure``, ``table``…) ne sont
    pas traduits : leur vocabulaire change d'un modèle à l'autre, et le deviner
    ferait dire au PAGE ce que le segmenteur n'a pas dit. Ils restent dans
    ``structure {type:…;}``.
    """
    if region.lines:
        return "TextRegion"
    label = region.region_type or ""
    if label in REGION_ELEMENTS:
        return label
    return _ALTO_NON_TEXT.get(label, "TextRegion")


def _page_region(region: Region) -> PageRegion:
    element = _element(region)
    coords = _points_from_bbox(region.geometry)
    children = tuple(_page_region(sous) for sous in region.regions)
    if element == "TextRegion":
        return PageTextRegion(
            id=region.id,
            # Le type que la lecture prête par défaut n'est pas réécrit : ce
            # serait faire dire au PAGE ce que la source ne disait pas.
            region_type=None if region.region_type == _TEXT else region.region_type,
            coords=coords,
            text_lines=tuple(_page_line(line) for line in region.lines),
            regions=children,
        )
    return PageGenericRegion(
        region_name=element,
        id=region.id,
        region_type=None if region.region_type == element else region.region_type,
        coords=coords,
        regions=children,
    )


def _page_reading_order(page: LayoutPage) -> ReadingOrderGroup | None:
    """Ordre de lecture PAGE, s'il y en a un à écrire.

    PAGE le porte explicitement, contrairement à ALTO où il n'est qu'implicite
    dans l'ordre des blocs. C'est l'une des raisons de tenir ce format : un
    ordre corrigé à la main survit à l'export.
    """
    if not page.reading_order:
        return None
    return ReadingOrderGroup(
        ordered=True,
        children=tuple(_page_order_member(m) for m in page.reading_order),
    )


def _page_order_member(member: str | OrderGroup) -> ReadingOrderNode:
    if isinstance(member, str):
        return ReadingOrderRef(region_ref=member)
    return ReadingOrderGroup(
        ordered=member.ordered,
        children=tuple(_page_order_member(m) for m in member.members),
    )


def _page_page(page: LayoutPage) -> PagePage:
    return PagePage(
        image_width=page.width,
        image_height=page.height,
        reading_order=_page_reading_order(page),
        regions=tuple(_page_region(region) for region in page.regions),
    )


def layout_to_page(layout: CanonicalLayout) -> PageDocument:
    """Assemble un ``CanonicalLayout`` en ``PageDocument`` sérialisable.

    Inverse de :func:`page_to_layout`. Les régions gardent leur **ordre
    déclaré** — contrairement à l'assemblage ALTO, qui les réordonne parce que
    ce format n'a pas d'autre façon d'exprimer la lecture ; ici l'ordre est
    écrit à part, donc le déplacer serait le dire deux fois.

    Lève ``PageWriteError`` si le layout n'est pas en pixels.
    """
    if layout.coordinate_unit != "pixel":
        raise PageWriteError(
            f"PAGE est en pixels ; ce layout est en {layout.coordinate_unit!r}, "
            "et le convertir demanderait une résolution que la source ne donne pas."
        )
    return PageDocument(pages=tuple(_page_page(page) for page in layout.pages))
