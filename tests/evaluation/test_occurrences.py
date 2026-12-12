"""Occurrences : chaque édition comptée, à sa place, sans en changer un compte.

Les blocs d'éditions sont tirés du chemin canonique qui fonde la statistique
``EditCounts`` : leurs S, D et I somment exactement aux comptes publiés, et
leurs intervalles recouvrent chacun des deux textes sans trou ni chevauchement
hors des caractères justes.
"""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from cinoc.evaluation._alignment import canonical_counts, canonical_path
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.occurrences import (
    check_counts,
    line_starts,
    occurrences,
    tolerated,
)
from cinoc.evaluation.statistics import EditCounts, canonical_edit_counts

_TEXT = st.text(alphabet="abcſ ", max_size=24)


@settings(max_examples=400, deadline=None)
@given(reference=_TEXT, hypothesis=_TEXT)
def test_the_path_counts_are_the_published_counts(
    reference: str, hypothesis: str
) -> None:
    path = canonical_path(reference, hypothesis)
    tags = [tag for tag, _, _ in path]
    assert (
        tags.count("replace"),
        tags.count("delete"),
        tags.count("insert"),
    ) == canonical_counts(reference, hypothesis)
    assert [i for t, i, _ in path if t != "insert"] == list(range(len(reference)))
    assert [j for t, _, j in path if t != "delete"] == list(range(len(hypothesis)))


@settings(max_examples=400, deadline=None)
@given(reference=_TEXT, hypothesis=_TEXT)
def test_occurrences_sum_to_the_statistic_and_quote_their_texts(
    reference: str, hypothesis: str
) -> None:
    found = occurrences(reference, hypothesis)
    check_counts(found, canonical_edit_counts(reference, hypothesis))
    for occurrence in found:
        assert (
            occurrence.reference == reference[occurrence.ref_start : occurrence.ref_end]
        )
        assert (
            occurrence.hypothesis
            == hypothesis[occurrence.hyp_start : occurrence.hyp_end]
        )
        assert occurrence.reference != occurrence.hypothesis
    assert [o.rank for o in found] == list(range(len(found)))
    starts = [o.ref_start for o in found]
    assert starts == sorted(starts)


def test_a_misread_pair_is_one_mixed_block() -> None:
    (first, second) = occurrences("rn moderne", "m modeme")
    assert (first.kind, first.reference, first.hypothesis) == ("mixed", "rn", "m")
    assert (second.reference, second.hypothesis) == ("rn", "m")
    assert first.after.startswith(" mode")


def test_pure_deletions_and_insertions() -> None:
    (gone,) = occurrences("abc", "")
    assert (gone.kind, gone.deletions, gone.hyp_start, gone.hyp_end) == (
        "deletion",
        3,
        0,
        0,
    )
    (added,) = occurrences("", "xy")
    assert (added.kind, added.insertions, added.ref_start, added.ref_end) == (
        "insertion",
        2,
        0,
        0,
    )
    assert occurrences("même", "même") == ()


def test_counts_that_disagree_are_refused() -> None:
    found = occurrences("chat", "chal")
    wrong = EditCounts(substitutions=0, deletions=1, insertions=1, reference_length=4)
    with pytest.raises(EvaluationError, match="contredirait le banc"):
        check_counts(found, wrong)


def _fold_long_s(text: str) -> str:
    return text.replace("ſ", "s")


def test_a_folded_difference_is_tolerated_and_a_real_one_is_not() -> None:
    found = tolerated("leſ chats ſont", "les chats sont", _fold_long_s)
    assert [(o.reference, o.hypothesis) for o in found] == [("ſ", "s"), ("ſ", "s")]
    # Une vraie erreur n'est jamais tolérée ; elle reste une occurrence comptée.
    assert tolerated("chat", "chal", _fold_long_s) == ()
    assert occurrences(_fold_long_s("leſ"), _fold_long_s("les")) == ()


def test_lines_are_located_only_when_the_profile_keeps_them() -> None:
    assert line_starts("abc\nſde\nf", _fold_long_s) == (0, 4, 8)
    assert line_starts("ab\ncd", lambda t: t.replace("\n", " ")) == (0, 3)
    # Une césure recollée fusionne deux lignes : la ligne n'est pas devinée.
    assert line_starts("ab-\ncd", lambda t: t.replace("-\n", "")) is None
