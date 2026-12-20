"""Les conventions d'écriture (D-449) : des données dont chaque exemple est
rejoué, et dont les profils intégrés bâtissent leur table."""

from __future__ import annotations

import pytest
import yaml

from cinoc.formats.text.conventions import (
    ConventionError,
    convention_table,
    load_conventions,
    parse_conventions,
    substitute,
)
from cinoc.formats.text.normalization import (
    BUILTIN_PROFILE_CONVENTIONS,
    NORMALIZATION_PROFILES,
)


def _item(**changes: object) -> dict[str, object]:
    item: dict[str, object] = {
        "id": "long_s",
        "labels": {"fr": "s long", "en": "long s"},
        "scope": "character",
        "forms": ["ſ"],
        "canonical": "s",
        "examples": {
            "positive": [["ainſi", "ainsi"]],
            "negative": [["ainsi", "ainfi"]],
        },
    }
    return {**item, **changes}


def _parse(*items: dict[str, object]) -> object:
    return parse_conventions(yaml.safe_dump(list(items), allow_unicode=True))


def test_the_shipped_conventions_load_with_the_minimum_set() -> None:
    ids = {c.id for c in load_conventions().items}
    assert {"apostrophe", "long_s", "ligature_oe", "ligature_ae", "dash"} <= ids
    assert {"u_v", "i_j", "line_end_hyphen"} <= ids
    for convention in load_conventions().items:
        assert convention.examples.positive and convention.examples.negative


def test_every_shipped_example_holds() -> None:
    """Le rejeu du chargement, refait ici à la lettre : positif = égal après
    cette seule convention (et différent avant), négatif = toujours différent."""
    for c in load_conventions().items:
        for a, b in c.examples.positive:
            assert a != b
            assert substitute(a, c.table) == substitute(b, c.table), c.id
        for a, b in c.examples.negative:
            assert substitute(a, c.table) != substitute(b, c.table), c.id


def _examples(
    positive: list[list[str]], negative: list[list[str]]
) -> dict[str, object]:
    return {"examples": {"positive": positive, "negative": negative}}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        (_examples([["a", "b"]], []), "invalide"),
        (_examples([["ainſi", "ainfi"]], [["a", "b"]]), "positif"),
        (_examples([["ainsi", "ainsi"]], [["a", "b"]]), "positif"),
        (_examples([["ainſi", "ainsi"]], [["ſ", "s"]]), "négatif"),
        ({"scope": "context"}, "invalide"),
        ({"forms": []}, "invalide"),
        ({"forms": ["ſ", "ſ"]}, "invalide"),
        ({"labels": {"fr": "x"}}, "invalide"),
        ({"id": "Long S"}, "invalide"),
    ],
)
def test_a_convention_that_fails_does_not_load(
    changes: dict[str, object], message: str
) -> None:
    with pytest.raises(ConventionError, match=message):
        _parse(_item(**changes))


def test_a_duplicate_id_is_refused() -> None:
    with pytest.raises(ConventionError, match="double"):
        _parse(_item(), _item())


def test_unknown_and_contradictory_conventions_are_refused() -> None:
    with pytest.raises(ConventionError, match="inconnue"):
        convention_table("nope")
    conventions = _parse(
        _item(),
        _item(
            id="long_s_f",
            canonical="f",
            examples={
                "positive": [["ainſi", "ainfi"]],
                "negative": [["ainsi", "ainfi"]],
            },
        ),
    )
    with pytest.raises(ConventionError, match="contradictoires"):
        conventions.table("long_s", "long_s_f")  # type: ignore[attr-defined]


def test_substitution_is_one_pass() -> None:
    assert substitute("uv", {"u": "v", "v": "u"}) == "vu"


def test_every_profile_table_is_built_from_its_declared_conventions() -> None:
    """Un profil intégré a une table diplomatique si et seulement si il
    nomme des conventions, et cette table est exactement leur réunion."""
    for name, profile in NORMALIZATION_PROFILES.items():
        declared = BUILTIN_PROFILE_CONVENTIONS.get(name, ())
        assert profile.diplomatic_table == convention_table(*declared), name
    assert set(BUILTIN_PROFILE_CONVENTIONS) <= set(NORMALIZATION_PROFILES)
