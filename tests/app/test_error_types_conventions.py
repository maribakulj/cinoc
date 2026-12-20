"""Une écriture, une description (D-449) : les types d'erreurs de nature
``convention`` et les conventions de ``formats/text/conventions.yaml`` se
répondent, et leurs deux descriptions concordent."""

from __future__ import annotations

import pytest

from cinoc.app.error_types import load_error_types
from cinoc.evaluation.occurrences import occurrences
from cinoc.evaluation.word_shape import WordPair, whole_words
from cinoc.formats.text.conventions import load_conventions
from cinoc.formats.text.normalization import BUILTIN_PROFILE_CONVENTIONS

#: Les types de convention **sans table de caractères**, donc sans convention
#: déclarée, et pourquoi. Une liste fermée : un nouveau type de convention doit
#: nommer une convention ou entrer ici avec sa raison.
NO_TABLE = {
    "quote": "guillemets « » „ “ ” : plusieurs familles sans forme canonique "
    "unique, aucun profil ne les replie",
    "leader_dots": "compte de points (…, ...., . . .), pas une substitution "
    "d'un signe par un autre",
    "superscript": "dépend du contexte (3e / 3°, ² / 2, ½ / 1/2) : pas une table "
    "de caractères",
    "punctuation_space": "espace devant ou derrière un signe : règle de contexte "
    "(spacing), sans forme canonique ; K4 en définira l'application",
}

#: Les écarts connus entre un type et sa convention : la forme que la convention
#: replie et que la règle du type ne reconnaît pas encore. À résorber avec K3b/K4,
#: pas en silence (changer la règle change l'empreinte de l'index).
KNOWN_GAPS = {
    ("line_end_hyphen", "‐\n"),
    ("line_end_hyphen", "‑\n"),
    ("line_end_hyphen", "–\n"),
}


def _convention_types() -> list[str]:
    return [r.id for r in load_error_types().rules if r.nature == "convention"]


def test_every_convention_type_names_a_convention_or_is_listed_without_table() -> None:
    rules = {r.id: r for r in load_error_types().rules}
    for type_id in _convention_types():
        named = bool(rules[type_id].conventions)
        assert named != (type_id in NO_TABLE), type_id
    assert set(NO_TABLE) <= set(_convention_types())


def test_every_declared_convention_is_used_by_a_profile_or_a_type() -> None:
    by_profile = {c for ids in BUILTIN_PROFILE_CONVENTIONS.values() for c in ids}
    by_type = {c for r in load_error_types().rules for c in r.conventions}
    for convention in load_conventions().items:
        assert convention.id in by_profile | by_type, convention.id


def _types(reference: str, hypothesis: str) -> set[str]:
    rules = load_error_types()
    return {
        rules.classify(
            o,
            WordPair(
                truth=whole_words(reference, o.ref_start, o.ref_end),
                read=whole_words(hypothesis, o.hyp_start, o.hyp_end),
                known=True,
            ),
        )
        for o in occurrences(reference, hypothesis)
    }


def test_a_type_recognises_every_form_its_conventions_fold() -> None:
    """Pour chaque convention nommée par un type, chaque forme repliée est, en
    contexte et dans les deux sens, une occurrence de ce type — sauf les écarts
    connus, listés."""
    for rule in load_error_types().rules:
        for name in rule.conventions:
            convention = load_conventions().get(name)
            for form in convention.forms:
                if (rule.id, form) in KNOWN_GAPS:
                    continue
                shown = (f"t{form}z", f"t{convention.canonical}z")
                for ref, hyp in (shown, shown[::-1]):
                    assert rule.id in _types(ref, hyp), (rule.id, name, ref, hyp)


def test_the_known_gaps_are_real() -> None:
    """Un écart listé qui se résorbe doit sortir de la liste."""
    for type_id, form in KNOWN_GAPS:
        rule = next(r for r in load_error_types().rules if r.id == type_id)
        found = (load_conventions().get(n) for n in rule.conventions)
        convention = next(c for c in found if form in c.forms)
        shown = (f"t{form}z", f"t{convention.canonical}z")
        assert not any(type_id in _types(*pair) for pair in (shown, shown[::-1]))


def test_an_unknown_convention_in_a_type_is_refused() -> None:
    from cinoc.app.error_types import ErrorTypeError, parse_error_types

    text = (
        "- id: long_s\n  nature: convention\n  conventions: [nope]\n"
        "  labels: {fr: s, en: s}\n  shapes: [{reference: 'ſ', hypothesis: 's'}]\n"
        "  examples: {positive: [['ſ', 's']], negative: [['s', 'f']]}\n"
    )
    with pytest.raises(ErrorTypeError, match="non déclarées"):
        parse_error_types(text)
    with pytest.raises(ErrorTypeError, match="réservé"):
        wrong_nature = text.replace("convention\n", "error\n", 1)
        parse_error_types(wrong_nature.replace("nope", "long_s"))
