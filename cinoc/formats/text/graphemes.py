"""Segmentation en graphèmes (clusters de graphèmes étendus, UAX #29), en
bibliothèque standard seule (``unicodedata``).

Le CER compte des points de code : une lettre écrite avec une marque
combinante (``uͤ`` = ``u`` + U+0364, ``q̃`` = ``q`` + U+0303, usuelles dans les
transcriptions de l'imprimé ancien et du manuscrit) coûte 2 quand elle est
omise ou mal lue, et une sortie qui l'écrit autrement que la vérité terrain
(NFD contre NFC, quand aucune forme précomposée n'existe) coûte une édition
même après NFC. La spécification d'évaluation OCR-D et dinglehopper comptent
des graphèmes ; ce module fournit la brique, ``graphemes(text)``.

Règles d'UAX #29 (GB#) **mises en œuvre** :

- GB3 : CR LF forme un seul graphème ; GB4, GB5 : une marque de contrôle
  (Cc, Zl, Zp, Cf hors ZWNJ et ZWJ) est seule ;
- GB6, GB7, GB8 : syllabes hangul en jamos L, V, T et syllabes précomposées
  LV, LVT ;
- GB9 : tout caractère de catégorie Mn ou Me, ZWNJ (U+200C), les sélecteurs
  de variante (FE00-FE0F, E0100-E01EF, de catégorie Mn), U+034F, les
  modificateurs d'émoji (1F3FB-1F3FF) et les étiquettes (E0020-E007F) se
  rattachent au caractère qui précède ; ZWJ (U+200D) aussi ;
- GB9a : toute marque d'espacement (catégorie Mc) se rattache au précédent ;
- GB11 : après PICTOGRAMME Extend* ZWJ, un pictogramme se rattache (séquences
  d'émoji : famille, profession) ;
- GB12, GB13 : les indicateurs régionaux se groupent deux à deux (drapeaux) ;
- GB999 : partout ailleurs, une coupure.

**Non mises en œuvre** (écarts assumés) : GB9b (Prepend : quelques signes
indiens et arabes précédant leur base, qui forment ici un graphème à part) ;
GB9c (conjonctions indiques, Unicode 15.1) ; les exceptions d'UAX à ``Mc``
(la table ``Grapheme_Cluster_Break=SpacingMark`` exclut quelques signes et en
ajoute quelques-uns de catégorie Lo : on prend ``Mc`` seule). *Extended_
Pictographic* n'est pas dans ``unicodedata`` : GB11 le décrit par des plages
(2190-2BFF, 1F000-1FAFF et quelques points isolés), plus large que la
propriété. Sur du latin, du grec, du cyrillique, de l'arabe et de l'hébreu, la
segmentation est celle d'UAX #29.

La version d'Unicode est celle de ``unicodedata.unidata_version``, déjà
enregistrée au protocole (``ProtocolDefinition.unicode_version``).
"""

from __future__ import annotations

import unicodedata

_CR, _LF, _CONTROL, _EXTEND, _ZWJ, _SPACING = (
    "CR", "LF", "Control", "Extend", "ZWJ", "SpacingMark",
)
_L, _V, _T, _LV, _LVT = "L", "V", "T", "LV", "LVT"
_RI, _PICT, _OTHER = "RI", "Pict", "Other"

_PICT_ISOLATED = frozenset(
    {0xA9, 0xAE, 0x203C, 0x2049, 0x2122, 0x2139, 0x3030, 0x303D, 0x3297, 0x3299}
)


def _hangul_kind(cp: int) -> str | None:
    if 0x1100 <= cp <= 0x115F or 0xA960 <= cp <= 0xA97C:
        return _L
    if 0x1160 <= cp <= 0x11A7 or 0xD7B0 <= cp <= 0xD7C6:
        return _V
    if 0x11A8 <= cp <= 0x11FF or 0xD7CB <= cp <= 0xD7FB:
        return _T
    if 0xAC00 <= cp <= 0xD7A3:
        return _LV if (cp - 0xAC00) % 28 == 0 else _LVT
    return None


def _kind(char: str) -> str:
    """La classe de coupure du caractère (``Grapheme_Cluster_Break`` approché)."""
    cp = ord(char)
    if cp == 0x0D:
        return _CR
    if cp == 0x0A:
        return _LF
    if cp == 0x200D:
        return _ZWJ
    if cp == 0x200C or 0x1F3FB <= cp <= 0x1F3FF or 0xE0020 <= cp <= 0xE007F:
        return _EXTEND
    if 0x1F1E6 <= cp <= 0x1F1FF:
        return _RI
    hangul = _hangul_kind(cp)
    if hangul is not None:
        return hangul
    category = unicodedata.category(char)
    if category in ("Mn", "Me"):
        return _EXTEND
    if category == "Mc":
        return _SPACING
    if category in ("Cc", "Zl", "Zp", "Cf"):
        return _CONTROL
    if (
        cp in _PICT_ISOLATED
        or 0x2190 <= cp <= 0x2BFF
        or 0x1F000 <= cp <= 0x1FAFF
        or 0x1FC00 <= cp <= 0x1FFFD
    ):
        return _PICT
    return _OTHER


_HANGUL_JOIN = {
    _L: frozenset({_L, _V, _LV, _LVT}),
    _LV: frozenset({_V, _T}),
    _V: frozenset({_V, _T}),
    _LVT: frozenset({_T}),
    _T: frozenset({_T}),
}


def graphemes(text: str) -> list[str]:
    """Les clusters de graphèmes de ``text``, dans l'ordre ; leur concaténation
    redonne ``text``. Texte vide : liste vide. Déterministe, sans état."""
    clusters: list[str] = []
    start = 0
    prev = ""  # classe du caractère précédent
    regionals = 0  # indicateurs régionaux consécutifs dans le cluster courant
    emoji = 0  # 1 : PICT Extend* ; 2 : PICT Extend* ZWJ
    for index, char in enumerate(text):
        kind = _kind(char)
        if index > 0:
            joined = (
                (prev == _CR and kind == _LF)
                if prev in (_CR, _LF, _CONTROL) or kind in (_CR, _LF, _CONTROL)
                else (
                    kind in (_EXTEND, _ZWJ, _SPACING)
                    or kind in _HANGUL_JOIN.get(prev, frozenset())
                    or (emoji == 2 and kind == _PICT)
                    or (prev == _RI and kind == _RI and regionals % 2 == 1)
                )
            )
            if not joined:
                clusters.append(text[start:index])
                start = index
                regionals = 0
                emoji = 0
        if kind == _RI:
            regionals += 1
        if kind == _PICT:
            emoji = 1
        elif kind == _ZWJ:
            emoji = 2 if emoji >= 1 else 0
        elif kind != _EXTEND:
            emoji = 0
        prev = kind
    if text:
        clusters.append(text[start:])
    return clusters


__all__ = ["graphemes"]
