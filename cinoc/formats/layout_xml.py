"""ALTO ou PAGE → ``CanonicalLayout``, le format **reconnu au contenu**.

Trois copies de la même reconnaissance vivaient en couches 3, 5 et 6 (vue
d'évaluation, sortie d'un outil de mise en page, vérité-terrain déposée) : une
seule ici, en couche 2, à côté des deux lecteurs qu'elle choisit (P5g 6, D-303).
Chaque appelant garde son erreur — elle dit **où** le XML était illisible.

Le format est déduit de la racine, pas de l'extension : les deux sortent en
``.xml``, et se fier au nom ferait dépendre la lecture d'une convention que
l'outil n'a pas promise.
"""

from __future__ import annotations

from typing import Literal

from cinoc.domain.layout import CanonicalLayout
from cinoc.formats._xml import safe_parse_xml
from cinoc.formats.alto.layout_map import alto_to_layout
from cinoc.formats.alto.parser import parse_alto
from cinoc.formats.pagexml import parse_pagexml
from cinoc.formats.pagexml.layout_map import page_to_layout


def layout_xml_kind(data: bytes) -> Literal["ALTO", "PAGE"]:
    """``PAGE`` si la tête du document nomme ``PcGts``/``PageContent``,
    ``ALTO`` sinon."""
    head = data[:4096].lower()
    return "PAGE" if b"pcgts" in head or b"pagecontent" in head else "ALTO"


def parse_layout_xml(data: bytes) -> CanonicalLayout:
    """Lit un ALTO ou un PAGE ; lève ``FormatError``/``ValueError`` s'il est
    illisible (``layout_xml_kind`` nomme le format pour le message)."""
    if layout_xml_kind(data) == "PAGE":
        return page_to_layout(parse_pagexml(data))
    return alto_to_layout(parse_alto(data))


#: Où une mise en page nomme le logiciel qui l'a produite : ALTO
#: (``OCRProcessing``/``processingSoftware``/``softwareName``) et PAGE
#: (``Metadata``/``Creator``).
_SOFTWARE_TAGS = frozenset({"softwareName", "Creator"})


def declared_software(data: bytes) -> tuple[str, ...]:
    """Les logiciels qu'une mise en page ALTO ou PAGE **déclare** l'avoir produite,
    dans l'ordre du document, sans doublon ; ``()`` si elle n'en nomme aucun ou si
    le XML est illisible (ce n'est qu'une déclaration : rien n'en dépend que des
    avertissements)."""
    root = safe_parse_xml(data)
    if root is None:
        return ()
    found: list[str] = []
    for element in root.iter():
        if not isinstance(element.tag, str):
            continue
        if _local(element.tag) in _SOFTWARE_TAGS and element.text:
            name = " ".join(element.text.split())
            if name and name not in found:
                found.append(name)
    return tuple(found)


def _local(tag: str) -> str:
    """Le nom local d'une balise lxml (``{ns}nom`` → ``nom``)."""
    return tag.rsplit("}", 1)[-1]


__all__ = ["declared_software", "layout_xml_kind", "parse_layout_xml"]
