"""``layout_text`` — l'**unique** projection d'une mise en page en texte (couche 2).

Le projecteur de vue (``layout_to_text`` d'une ``ProjectionSpec``) et l'étape
``projection`` des recettes l'appellent tous deux : deux projections de la même
mise en page ne donnent jamais le même texte, et un candidat parfait n'avait pas
un CER nul (M7). Le texte est **une ligne par ligne** de texte, séparées par
``\\n`` — aucune ligne vide entre blocs, ni entre pages.

**Ordre de lecture** (``LayoutPage.reading_order``). La suite racine est
ordonnée ; un groupe ordonné se lit dans l'ordre de ses membres ; les membres
d'un groupe **non ordonné** se lisent dans un **ordre géométrique canonique**
(N7, O14) — ``(y0, x0, y1, x1, texte, id)`` : la boîte englobante du membre (l'union
des boîtes de ses régions), son texte, puis le plus petit identifiant de région qu'il
contient, qui ne départage que des membres de même boîte et de même texte — jamais
dans l'ordre de déclaration : permuter les déclarations ne change pas le texte.
Un membre sans aucune géométrie est rangé **après** les autres, par identifiant :
la vue impose alors un ordre que ni la géométrie ni la vérité terrain ne donnent,
et l'observation le dit (``order_by_id``, :func:`layout_order_by_id`). Un
identifiant qui nomme un bloc composé se lit comme ses feuilles, dans l'ordre
déclaré ; une région que l'ordre **ne nomme pas** se lit après les régions nommées,
dans le même ordre canonique — jamais dans l'ordre de déclaration —
et la référence ne l'ordonne avec aucune autre (:func:`ordered_pairs`).
La vue texte impose ainsi un ordre là où la vérité terrain n'en impose pas ; la
métrique insensible à l'ordre des lignes est ``fca``.
"""

from __future__ import annotations

from collections.abc import Iterator

from cinoc.domain.layout import CanonicalLayout, LayoutPage, Line, OrderGroup, Region
from cinoc.formats._geometry import geometry_box


def region_units(region: Region) -> Iterator[Region]:
    """Ce qui **se lit** d'une région, dans l'ordre déclaré : ses feuilles, et son
    propre texte quand un bloc composé en porte à son niveau, avant ses enfants."""
    if region.regions:
        if region.lines:
            yield region
        for child in region.regions:
            yield from region_units(child)
    else:
        yield region


def _all_regions(regions: tuple[Region, ...]) -> Iterator[Region]:
    for region in regions:
        yield region
        yield from _all_regions(region.regions)


def _sort_key(
    leaves: list[Region],
) -> tuple[int, float, float, float, float, str, str]:
    """``(rang, y0, x0, y1, x1, texte, plus petit id)`` d'un membre : la boîte de
    l'union de ses régions, puis son texte, puis — pour des régions de même boîte et
    de même texte seulement — le plus petit identifiant. Sans aucune géométrie, le
    rang 1 (après les autres) et l'identifiant seul : ni boîte ni ordre à lire."""
    boxes = [b for r in leaves if (b := geometry_box(r.geometry)) is not None]
    smallest = min(r.id for r in leaves)
    if not boxes:
        return 1, 0, 0, 0, 0, "", smallest
    text = "\n".join(line.text for r in leaves for line in r.lines)
    return (
        0,
        min(b[1] for b in boxes),
        min(b[0] for b in boxes),
        max(b[3] for b in boxes),
        max(b[2] for b in boxes),
        text,
        smallest,
    )


class _Linearizer:
    def __init__(self, page: LayoutPage) -> None:
        self._by_id: dict[str, Region] = {}
        for region in _all_regions(page.regions):
            self._by_id.setdefault(region.id, region)
        self.by_id_used = False

    def element(self, element: str | OrderGroup) -> list[Region]:
        if isinstance(element, str):
            region = self._by_id.get(element)
            return [] if region is None else list(region_units(region))
        if element.ordered:
            return [r for m in element.members for r in self.element(m)]
        members = [leaves for m in element.members if (leaves := self.element(m))]
        keys = [_sort_key(leaves) for leaves in members]
        if len(members) > 1 and any(key[0] == 1 for key in keys):
            self.by_id_used = True
        ranked = sorted(zip(keys, range(len(members)), strict=True))
        return [r for _, index in ranked for r in members[index]]


def reading_sequence(page: LayoutPage) -> tuple[tuple[Region, ...], bool]:
    """Ce qui se lit de ``page`` (:func:`region_units`) dans l'ordre de lecture
    (voir le module), et vrai si un membre sans géométrie y a été rangé par
    identifiant."""
    walker = _Linearizer(page)
    seen: set[int] = set()
    ordered: list[Region] = []
    for element in page.reading_order:
        for region in walker.element(element):
            if id(region) not in seen:
                seen.add(id(region))
                ordered.append(region)
    unnamed = [
        region
        for top in page.regions
        for region in region_units(top)
        if id(region) not in seen
    ]
    keys = [_sort_key([region]) for region in unnamed]
    if len(unnamed) > 1 and any(key[0] == 1 for key in keys):
        walker.by_id_used = True
    ordered.extend(
        region
        for _, region in sorted(zip(keys, unnamed, strict=True), key=lambda kr: kr[0])
    )
    return tuple(ordered), walker.by_id_used


def ordered_pairs(
    page: LayoutPage, sequence: tuple[Region, ...]
) -> set[tuple[int, int]]:
    """Les paires ``(a, b)`` — des rangs dans ``sequence``, les feuilles de
    ``page`` dans l'ordre de lecture — que la page **ordonne** : a avant b, à
    travers un groupe ordonné (la suite racine l'est). Un groupe non ordonné
    n'ordonne aucun de ses membres entre eux. Un bloc composé nommé par l'ordre
    ordonne ses feuilles dans l'ordre déclaré. Une région que l'ordre **ne nomme
    pas** n'est ordonnée avec aucune autre : aucune paire ne la contient."""
    by_id: dict[str, Region] = {}
    for region in _all_regions(page.regions):
        by_id.setdefault(region.id, region)
    rank = {id(region): k for k, region in enumerate(sequence)}

    def leaves(element: str | OrderGroup) -> list[int]:
        if isinstance(element, str):
            region = by_id.get(element)
            if region is None:
                return []
            return [rank[id(r)] for r in region_units(region)]
        return [k for member in element.members for k in leaves(member)]

    def relation(
        elements: tuple[str | OrderGroup, ...], ordered: bool
    ) -> set[tuple[int, int]]:
        found: set[tuple[int, int]] = set()
        spans = [leaves(e) for e in elements]
        for element, span in zip(elements, spans, strict=True):
            if isinstance(element, OrderGroup):
                found |= relation(element.members, element.ordered)
            elif len(span) > 1:
                found |= {(a, b) for k, a in enumerate(span) for b in span[k + 1 :]}
        if ordered:
            for k, span in enumerate(spans):
                for later in spans[k + 1 :]:
                    found |= {(a, b) for a in span for b in later}
        return found

    return relation(page.reading_order, True)


def text_lines(layout: CanonicalLayout) -> tuple[Line, ...]:
    """Les lignes non vides de ``layout``, dans l'ordre de lecture : celles que
    :func:`layout_text` met bout à bout, dans le même ordre — la ligne ``k`` du
    texte est ``text_lines(layout)[k - 1]``, avec sa géométrie."""
    return tuple(
        line
        for page in layout.pages
        for region in reading_sequence(page)[0]
        for line in region.lines
        if line.text
    )


def layout_text(layout: CanonicalLayout) -> str:
    """Le texte de ``layout`` : une ligne par ligne non vide, dans l'ordre de
    lecture, séparées par ``\\n``."""
    return "\n".join(line.text for line in text_lines(layout))


def layout_order_by_id(layout: CanonicalLayout) -> bool:
    """Vrai si la projection de ``layout`` a rangé par identifiant un membre sans
    géométrie d'un groupe non ordonné (l'étiquette ``order_by_id``)."""
    return any(reading_sequence(page)[1] for page in layout.pages)


__all__ = [
    "layout_order_by_id",
    "layout_text",
    "ordered_pairs",
    "reading_sequence",
    "region_units",
    "text_lines",
]
