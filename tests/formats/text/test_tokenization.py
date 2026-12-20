"""Découpage en mots OCR-D et suite des signes de ponctuation (K1, D-447)."""

from __future__ import annotations

import pytest

from cinoc.formats.text import ocrd_words, punctuation_marks


@pytest.mark.parametrize(
    ("text", "attendu"),
    [
        ("trois; puis", ["trois", "puis"]),
        ("trois ; puis", ["trois", "puis"]),
        ("« Allons »", ["Allons"]),
        ("«Allons»", ["Allons"]),
        ("peut-être, l'an", ["peut-être", "l'an"]),
        ("aujourd’hui", ["aujourd’hui"]),
        ("...", []),
        ("1.234,", ["1.234"]),
        ("", []),
        ("  a \n b\t", ["a", "b"]),
    ],
)
def test_ocrd_words(text: str, attendu: list[str]) -> None:
    assert ocrd_words(text) == attendu


def test_ocrd_words_strips_symbols_and_separators_at_the_edges() -> None:
    # « $ » est un symbole (S), l'espace insécable une espace (Z) : retirés en bord.
    assert ocrd_words("$12 €") == ["12"]


def test_punctuation_marks_in_order() -> None:
    assert punctuation_marks("«Allons», dit-il.") == ["«", "»", ",", "-", "."]
    assert punctuation_marks("sans signe") == []
