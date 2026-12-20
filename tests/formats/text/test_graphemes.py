"""Segmentation en graphèmes, bibliothèque standard seule (K6, D-453)."""

from __future__ import annotations

import unicodedata

import pytest

from cinoc.formats.text import graphemes


@pytest.mark.parametrize(
    ("text", "attendu"),
    [
        ("uͤ", ["uͤ"]),  # u + e en exposant : un graphème
        ("q̃", ["q̃"]),  # q tilde
        ("é", ["é"]),  # é NFC
        ("é", ["é"]),  # é NFD
        ("👨‍👩‍👧", ["👨‍👩‍👧"]),  # famille
        ("🇫🇷🇩🇪", ["🇫🇷", "🇩🇪"]),  # deux drapeaux
        ("🇫🇷🇩", ["🇫🇷", "🇩"]),  # un indicateur régional isolé reste seul
        ("\r\n", ["\r\n"]),
        ("\n\n", ["\n", "\n"]),
        ("a️", ["a️"]),  # sélecteur de variante
        ("👍🏽", ["👍🏽"]),  # modificateur d'émoji
        ("a‍b", ["a‍", "b"]),  # ZWJ hors émoji : ne lie pas une lettre
        ("각", ["각"]),  # jamos L V T
        ("한국", ["한", "국"]),
        ("", []),
        ("abc", ["a", "b", "c"]),
    ],
)
def test_graphemes(text: str, attendu: list[str]) -> None:
    assert graphemes(text) == attendu
    assert "".join(graphemes(text)) == text


def test_french_nfc_text_is_one_grapheme_per_code_point() -> None:
    text = unicodedata.normalize(
        "NFC", "À l'été, œuvres déjà « ſçavantes » : Ça, où naïveté ?\n\tFin."
    )
    assert graphemes(text) == list(text)


def test_nfd_text_has_fewer_graphemes_than_code_points() -> None:
    text = unicodedata.normalize("NFD", "éàü")
    assert len(text) == 6
    assert len(graphemes(text)) == 3


def test_deterministic() -> None:
    text = "uͤq̃ 👨‍👩‍👧 🇫🇷 é\r\n"
    assert graphemes(text) == graphemes(text)
