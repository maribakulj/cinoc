"""DocLang (Granite Docling) → ``CanonicalLayout`` — couche 2.

DocLang est la sortie de Granite Docling V2 : une suite d'**éléments** balisés
(``<text>``, ``<heading level="2">``, ``<page_header>``, ``<picture>``…), chacun
ouvert par **quatre** ``<location value="…"/>`` — ``x0, y0, x1, y1`` sur une grille
de :data:`GRID` pas, à rapporter aux dimensions de l'image lue — puis son texte, en
clair ou en ``CDATA``.

Le lecteur est **tolérant**, et il doit l'être : un modèle génératif rend parfois un
document mal formé (balise non fermée, sortie tronquée au plafond de jetons). Un
parseur XML le refuserait en entier et la page passerait pour blanche ; ici chaque
élément se lit pour lui-même, de son groupe de positions au suivant. Aucun XML n'est
donc interprété : ni entité externe ni DTD n'ont de prise (``html.unescape`` ne
décode que les références de caractères).

Chaque élément devient une **région** localisée, typée par sa balise (le texte d'un
``<heading>`` est un titre), portant une ligne par ligne non blanche de son texte —
**sans géométrie** : DocLang ne localise pas les lignes, on n'en invente pas. Un
élément sans texte (``<picture>``) reste une région sans ligne. Un élément sans
groupe de quatre positions n'a pas de lieu : il est ignoré, comme le texte hors de
tout élément. L'ordre des éléments est l'ordre de lecture du modèle
(``reading_order``).
"""

from __future__ import annotations

import html
import re

from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    Region,
)

#: Le pas de la grille des positions DocLang (vérifié sur la presse BnF : une
#: position ``g`` vaut ``g · largeur / 512`` pixels).
GRID = 512

_LOCATION = r'<location\s+value="(\d+)"\s*/>'
_FOUR = re.compile(r"((?:" + _LOCATION + r"\s*){4})")
_VALUE = re.compile(_LOCATION)
_CDATA = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.S)
_TAG = re.compile(r"<[^>]*>")
#: La dernière balise **ouvrante** (non auto-fermante) avant les positions : le type
#: de l'élément.
_OPENING = re.compile(r"<([A-Za-z_][\w-]*)(?:\s[^>]*)?(?<!/)>")
_SPACES = re.compile(r"[ \t\r\f\v]+")


def _element_text(chunk: str) -> str:
    """Le texte d'un élément : CDATA en clair, balises retirées, références de
    caractères décodées, une ligne par ligne non blanche."""
    chunk = _CDATA.sub(lambda m: html.escape(m.group(1), quote=False), chunk)
    text = html.unescape(_TAG.sub(" ", chunk))
    lines = (_SPACES.sub(" ", part).strip() for part in text.split("\n"))
    return "\n".join(line for line in lines if line)


def _box(values: list[int], width: int, height: int) -> Geometry | None:
    x0, y0, x1, y1 = (
        min(width, round(values[0] * width / GRID)),
        min(height, round(values[1] * height / GRID)),
        min(width, round(values[2] * width / GRID)),
        min(height, round(values[3] * height / GRID)),
    )
    if x1 <= x0 or y1 <= y0:
        return None
    return Geometry(bbox=BBox(x=x0, y=y0, width=x1 - x0, height=y1 - y0))


def doclang_to_layout(doclang: str, *, width: int, height: int) -> CanonicalLayout:
    """Une page DocLang lue sur une image de ``width`` × ``height`` pixels (voir le
    module)."""
    if width < 1 or height < 1:
        raise ValueError(f"doclang : dimensions invalides ({width} × {height}).")
    parts = _FOUR.split(doclang)
    regions: list[Region] = []
    # ``split`` avec un groupe capturant rend [avant, groupe, *sous-groupes, après…] :
    # le groupe des quatre positions, puis la dernière position capturée.
    step = 2 + 1
    for k in range(1, len(parts), step):
        values = [int(v) for v in _VALUE.findall(parts[k])]
        before, after = parts[k - 1], parts[k + 2] if k + 2 < len(parts) else ""
        tags = _OPENING.findall(before)
        kind = tags[-1] if tags else None
        text = _element_text(after)
        regions.append(
            Region(
                id=f"e{len(regions) + 1}",
                region_type=kind,
                geometry=_box(values, width, height),
                lines=tuple(Line(text=line) for line in text.split("\n") if line),
            )
        )
    return CanonicalLayout(
        pages=(
            LayoutPage(
                width=width,
                height=height,
                regions=tuple(regions),
                reading_order=tuple(region.id for region in regions),
            ),
        )
    )


__all__ = ["GRID", "doclang_to_layout"]
