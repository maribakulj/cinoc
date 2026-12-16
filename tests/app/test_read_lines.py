"""Les lignes de VT face à ce qui y est lu (D-440) : relues des occurrences que
l'index a rangées, sans réaligner — donc sans pouvoir le contredire."""

from __future__ import annotations

import random

import pytest

from cinoc.app._indexed_unit import _line_of
from cinoc.app.document_errors import ReadLine, read_lines
from cinoc.app.error_search import OccurrenceRow
from cinoc.evaluation.occurrences import line_starts, occurrences


def _lines(reference: str, hypothesis: str) -> tuple[ReadLine, ...]:
    starts = line_starts(reference, str)
    assert starts is not None
    found = [
        OccurrenceRow(
            **o.model_dump(),
            view="v",
            metric="cer",
            pipeline="p",
            document="d",
            line=_line_of(starts, o),
            rule=None,
            error_type="other",
            truth_word="",
            read_word="",
            attested=None,
            word_distance=None,
        )
        for o in occurrences(reference, hypothesis)
    ]
    spans = [
        (k, start, start + len(text))
        for k, (start, text) in enumerate(
            zip(starts, reference.split("\n"), strict=True), start=1
        )
    ]
    return read_lines(reference, spans, found)


def _read(line: ReadLine) -> tuple[str, str]:
    return (
        "".join(p.reference for p in line.pieces),
        "".join(p.hypothesis for p in line.pieces),
    )


def test_each_line_faces_what_was_read_there() -> None:
    lines = _lines(
        "Icy commence\nle prologue\nde Jehan", "Icy commence\nle prologve\nde Jean"
    )
    assert [_read(line) for line in lines] == [
        ("Icy commence", "Icy commence"),
        ("le prologue", "le prologve"),
        ("de Jehan", "de Jean"),
    ]
    (wrong,) = [p for p in lines[1].pieces if p.rank is not None]
    assert (wrong.reference, wrong.hypothesis) == ("u", "v")


def test_a_lost_line_is_shown_lost_at_its_own_place() -> None:
    first, lost, last = _lines("abc\nxyz\ndef", "abc\ndef")
    assert _read(first) == ("abc", "abc") and _read(last) == ("def", "def")
    assert _read(lost)[0].strip() == "xyz" and _read(lost)[1] == ""


def test_lines_lost_in_one_block_are_each_marked() -> None:
    lines = _lines("abc\nxyz\nuvw\ndef", "abc\ndef")
    assert [_read(line)[0].strip() for line in lines] == ["abc", "xyz", "uvw", "def"]
    assert [_read(line)[1] for line in lines] == ["abc", "", "", "def"]
    assert all(p.rank is not None for line in lines[1:3] for p in line.pieces)


@pytest.mark.parametrize("seed", range(40))
def test_nothing_is_lost_nor_written_twice(seed: int) -> None:
    """Sur des textes abîmés au hasard : les lectures mises bout à bout redonnent
    la sortie entière — aux seuls sauts de ligne justes près —, et chaque ligne
    porte tout son texte de VT."""
    rng = random.Random(seed)
    reference = "\n".join(
        "".join(rng.choice("abcde ") for _ in range(rng.randint(0, 12)))
        for _ in range(rng.randint(1, 8))
    )
    hypothesis = "".join(
        rng.choice(["", c + "x", "z", "\n"]) if rng.random() < 0.3 else c
        for c in reference
    )
    lines = _lines(reference, hypothesis)
    read = "".join(_read(line)[1] for line in lines)
    assert read.replace("\n", "") == hypothesis.replace("\n", "")
    for line, text in zip(lines, reference.split("\n"), strict=True):
        assert _read(line)[0].strip("\n") == text
