"""La distance de forme entre deux mots : ce que l'œil confond coûte peu, un autre mot
coûte cher, et un mot remplacé se distingue d'un mot coupé ou mal lu."""

from __future__ import annotations

import pytest

from cinoc.evaluation.word_shape import FAR, WordPair, shape_distance, whole_words


@pytest.mark.parametrize(
    ("truth", "read", "distance"),
    [
        ("jour", "jour", 0.0),
        ("jour", "jonr", 0.4),  # u et n se ressemblent
        ("maison", "rnaison", 0.4),  # m et rn aussi
        ("élève", "eleve", 0.4),  # deux accents
        ("Roi", "roi", 0.2),
        ("ainſi", "ainsi", 0.0),  # la même lettre, écrite autrement
        ("cœur", "coeur", 0.0),
        ("con- seil", "conseil", 0.0),  # la coupure de ligne n'est pas une lettre
        ("Walhs", "Wahls", 1.0),  # deux lettres interverties
        ("principe", "prince", 2.0),
    ],
)
def test_what_the_eye_confuses_costs_little(
    truth: str, read: str, distance: float
) -> None:
    assert shape_distance(truth, read) == pytest.approx(distance)
    assert shape_distance(read, truth) == pytest.approx(distance)


@pytest.mark.parametrize("word", ["", "1843", "--", "deux mots", "w�rt", "2e", "nid)t"])
def test_only_single_words_of_letters_are_compared(word: str) -> None:
    assert shape_distance(word, "mot") is None
    assert not WordPair(word, "mot", known=True).replaced


@pytest.mark.parametrize(
    ("truth", "read", "replaced"),
    [
        ("Monseigneur,", "Monsieur,", True),
        ("encloué", "enlevé", True),
        ("septante- deux", "soixante- deux", True),
        ("jour", "jonr", False),  # mal lu
        ("mais", "mois", False),  # trop proche : la distance ne tranche pas
        ("sommeil", "somme", False),  # coupé
        ("sulte", "résulte", False),  # complété
        ("de", "au", False),  # trop court
        ("compagnie", "mais", False),  # deux voisins, l'un perdu
    ],
)
def test_a_replaced_word_is_far_and_whole(
    truth: str, read: str, replaced: bool
) -> None:
    assert WordPair(truth, read, known=True).replaced is replaced
    # Un mot que la VT du run n'écrit nulle part n'est pas un autre mot réel.
    assert not WordPair(truth, read, known=False).replaced
    assert not WordPair(truth, read, known=None).replaced


def test_the_threshold_leaves_two_confusions_and_one_wrong_letter_out() -> None:
    distance = shape_distance("nature", "uatnrx")
    assert distance is not None and distance >= FAR
    assert (shape_distance("nature", "uatnre") or 0) < FAR


def test_whole_words_extend_to_the_blanks() -> None:
    text = "dit Monseigneur, alors"
    assert whole_words(text, 8, 9) == "Monseigneur,"
    assert whole_words(text, 0, 5) == "dit Monseigneur,"
