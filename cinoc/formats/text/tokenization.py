"""Découpage en mots « OCR-D » et suite des signes de ponctuation.

Le découpage de ``wer`` coupe aux blancs (``str.split``, comme jiwer) : une
chaîne qui écrit ``trois ;`` paie deux mots faux contre ``trois;``. Les outils
d'évaluation de textes patrimoniaux (ISRI/ocreval, dinglehopper, spécification
d'évaluation d'OCR-D) retirent la ponctuation des mots ; la parole mesure la
ponctuation à part. Ce module fournit les deux briques, en bibliothèque
standard seule (``unicodedata``) :

- ``ocrd_words`` : mots coupés aux blancs, ponctuation retirée en tête et en
  fin de mot ;
- ``punctuation_marks`` : la suite des signes de ponctuation, dans l'ordre.

Ce n'est pas la segmentation en mots d'UAX #29, qui demanderait une
bibliothèque hors de la liste blanche de la couche 3.
"""

from __future__ import annotations

import unicodedata


def _is_edge(char: str) -> bool:
    """Vrai pour un caractère retiré en bord de mot : catégorie P, S ou Z."""
    return unicodedata.category(char)[0] in ("P", "S", "Z")


def ocrd_words(text: str) -> list[str]:
    """Les mots de ``text`` : coupés aux blancs, puis débarrassés des caractères
    de catégorie Unicode P, S ou Z en tête et en fin ; un mot vidé disparaît.

    La ponctuation interne reste (``peut-être``, ``l'an``, ``1.234``).
    """
    words: list[str] = []
    for token in text.split():
        start, end = 0, len(token)
        while start < end and _is_edge(token[start]):
            start += 1
        while end > start and _is_edge(token[end - 1]):
            end -= 1
        if start < end:
            words.append(token[start:end])
    return words


def punctuation_marks(text: str) -> list[str]:
    """Les caractères de catégorie Unicode P de ``text``, dans l'ordre."""
    return [char for char in text if unicodedata.category(char)[0] == "P"]


__all__ = ["ocrd_words", "punctuation_marks"]
