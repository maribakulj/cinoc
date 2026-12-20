"""Les types d'erreurs (couche 6, E5) : des règles en données, chacune prouvée
par ses exemples.

Une occurrence de l'index (un bloc d'éditions contigu du CER,
``evaluation.occurrences``) reçoit le type de la **première** règle qui la
reconnaît, dans l'ordre du fichier ``error_types.yaml`` ; aucune règle :
``other``. Une règle est une donnée, comme un profil de normalisation : un
identifiant, ses libellés FR/EN, et une ou plusieurs **formes** — des motifs
(expressions régulières) sur ce que la référence attend, ce que la sortie lit,
et au besoin le contexte qui précède ou qui suit.

**Une règle sans exemple ne se charge pas.** Chacune porte des exemples
positifs (une paire de textes dont au moins une occurrence reçoit ce type) et
négatifs (une paire dont aucune occurrence ne le reçoit). Ils sont rejoués au
chargement, sur la classification **complète** — un exemple masqué par une règle
placée avant échoue aussi — et par la suite de tests : un fichier dont un
exemple échoue n'est jamais utilisé.

Le type n'entre dans aucun chiffre du banc : il range les occurrences de
l'index, il ne change ni leur nombre ni le CER. La part de ``other`` est
montrée partout où les types le sont.

Distinct de la taxonomie du rapport (``evaluation.taxonomy``), qui classe des
**mots** en huit classes fermées pour l'analyse d'un run : ces types-ci
rangent les occurrences au caractère que la page Erreurs, ``cinoc errors`` et
l'agent consultent.
"""

from __future__ import annotations

import hashlib
import re
from functools import cache
from importlib import resources
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cinoc.domain.errors import CinocError
from cinoc.evaluation.occurrences import Occurrence, occurrences
from cinoc.evaluation.word_shape import WordPair, whole_words
from cinoc.formats.text.conventions import load_conventions
from cinoc.formats.text.normalization import strip_diacritics

#: Ce que dit un type : une autre façon d'écrire le même signe (un tiret long pour
#: un tiret court), un défaut de la VT (un caractère qu'elle dit illisible), ou une
#: lecture fausse. Le choix se lit dans le fichier de règles ; il sert à recalculer
#: un taux sans les écarts de convention.
Nature = Literal["convention", "truth", "error"]
NATURES: tuple[Nature, ...] = ("convention", "truth", "error")

#: Le type d'une occurrence qu'aucune règle ne reconnaît : une erreur, faute de
#: preuve du contraire.
OTHER = "other"
OTHER_LABELS = {"fr": "autre (non classée)", "en": "other (unclassified)"}

_ID = re.compile(r"[a-z][a-z0-9_]*")


class ErrorTypeError(CinocError):
    """Une règle invalide, sans exemple, ou dont un exemple échoue."""


class Shape(BaseModel):
    """Une forme reconnue : chaque motif présent doit tenir. ``reference`` et
    ``hypothesis`` s'appliquent au texte **entier** de chaque côté de
    l'occurrence ; ``before`` doit finir le contexte qui précède, ``after``
    commencer celui qui suit. ``equal_ignoring`` : les deux côtés, non vides,
    sont le même texte une fois la casse ou les accents ignorés — ce que deux
    motifs, chacun sur son côté, ne savent pas dire. ``replaced_word`` : le mot entier
    où tombe l'occurrence est lu comme un autre mot réel, que sa forme n'explique pas
    (``evaluation.word_shape``)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    reference: str | None = None
    hypothesis: str | None = None
    before: str | None = None
    after: str | None = None
    equal_ignoring: Literal["case", "diacritics"] | None = None
    replaced_word: Literal[True] | None = None

    @model_validator(mode="after")
    def _compiles(self) -> Shape:
        if not any(
            (self.reference, self.hypothesis, self.equal_ignoring, self.replaced_word)
        ):
            raise ValueError(
                "une forme dit au moins reference, hypothesis, equal_ignoring ou "
                "replaced_word"
            )
        for pattern in (self.reference, self.hypothesis, self.before, self.after):
            if pattern is not None:
                re.compile(pattern)
        return self

    def matches(self, occurrence: Occurrence, words: WordPair) -> bool:
        return (
            _full(self.reference, occurrence.reference)
            and _full(self.hypothesis, occurrence.hypothesis)
            and (
                self.before is None
                or re.search(f"(?:{self.before})\\Z", occurrence.before) is not None
            )
            and (
                self.after is None or re.match(self.after, occurrence.after) is not None
            )
            and _same(self.equal_ignoring, occurrence)
            and (self.replaced_word is None or words.replaced)
        )


class Examples(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    #: Paires (référence, sortie) : au moins une occurrence reçoit ce type.
    positive: tuple[tuple[str, str], ...] = Field(min_length=1)
    #: Paires (référence, sortie) : aucune occurrence ne reçoit ce type.
    negative: tuple[tuple[str, str], ...] = Field(min_length=1)


class ErrorType(BaseModel):
    """Une règle : son identifiant, ses libellés, ses formes, ses exemples."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    nature: Nature
    labels: dict[str, str]
    shapes: tuple[Shape, ...] = Field(min_length=1)
    examples: Examples
    #: Les conventions déclarées (``formats/text/conventions.yaml``) que cette règle
    #: reconnaît dans les textes : la même écriture, décrite une fois côté profils
    #: et une fois ici, et un test vérifie que les deux concordent. Réservé à
    #: ``nature: convention`` ; une règle de convention qui n'a pas de table de
    #: caractères (espaces, exposants, guillemets…) n'en nomme aucune.
    conventions: tuple[str, ...] = ()

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not _ID.fullmatch(value) or value == OTHER:
            raise ValueError(f"identifiant invalide ou réservé : {value!r}")
        return value

    @field_validator("labels")
    @classmethod
    def _labels(cls, value: dict[str, str]) -> dict[str, str]:
        if set(value) != {"fr", "en"} or not all(v.strip() for v in value.values()):
            raise ValueError("libellés attendus : fr et en, non vides")
        return value

    @model_validator(mode="after")
    def _conventions_are_declared(self) -> ErrorType:
        if self.conventions and self.nature != "convention":
            raise ValueError(
                f"{self.id} : « conventions » est réservé à nature: convention"
            )
        declared = {item.id for item in load_conventions().items}
        unknown = [c for c in self.conventions if c not in declared]
        if unknown:
            raise ValueError(f"{self.id} : conventions non déclarées : {unknown}")
        return self

    def matches(self, occurrence: Occurrence, words: WordPair) -> bool:
        return any(shape.matches(occurrence, words) for shape in self.shapes)


class ErrorTypes(BaseModel):
    """Le jeu de règles, dans son ordre de priorité, et son empreinte."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rules: tuple[ErrorType, ...]
    #: SHA-256 du fichier : l'index la garde, un autre jeu le fait reconstruire.
    digest: str

    def classify(self, occurrence: Occurrence, words: WordPair) -> str:
        """Le type de ``occurrence``, qui tombe dans les mots ``words`` : la première
        règle qui la reconnaît."""
        for rule in self.rules:
            if rule.matches(occurrence, words):
                return rule.id
        return OTHER

    def labels(self, lang: str) -> dict[str, str]:
        """Identifiant → libellé, ``other`` compris."""
        found = {rule.id: rule.labels[lang] for rule in self.rules}
        return {**found, OTHER: OTHER_LABELS[lang]}

    def nature(self, error_type: str) -> Nature:
        """La nature d'un type ; ``other`` est une erreur."""
        return next((r.nature for r in self.rules if r.id == error_type), "error")

    def of_nature(self, *natures: Nature) -> tuple[str, ...]:
        """Les types de ces natures, dans l'ordre des règles, ``other`` à la fin."""
        ids = (*(rule.id for rule in self.rules), OTHER)
        return tuple(i for i in ids if self.nature(i) in natures)


def parse_error_types(text: str) -> ErrorTypes:
    """Valide un jeu de règles et **rejoue** chaque exemple ; refuse en
    nommant la règle et l'exemple en défaut."""
    raw: Any = yaml.safe_load(text)
    if not isinstance(raw, list):
        raise ErrorTypeError("error_types : une liste de règles est attendue.")
    try:
        rules = tuple(ErrorType.model_validate(item) for item in raw)
    except ValueError as exc:
        raise ErrorTypeError(f"error_types : règle invalide : {exc}") from exc
    ids = [rule.id for rule in rules]
    if len(set(ids)) != len(ids):
        raise ErrorTypeError(f"error_types : identifiant en double dans {ids}.")
    loaded = ErrorTypes(rules=rules, digest=hashlib.sha256(text.encode()).hexdigest())
    for rule in rules:
        for reference, hypothesis in rule.examples.positive:
            if rule.id not in _types(loaded, reference, hypothesis):
                raise ErrorTypeError(
                    f"règle {rule.id!r} : l'exemple positif "
                    f"{reference!r} → {hypothesis!r} n'en reçoit pas le type."
                )
        for reference, hypothesis in rule.examples.negative:
            if rule.id in _types(loaded, reference, hypothesis):
                raise ErrorTypeError(
                    f"règle {rule.id!r} : l'exemple négatif "
                    f"{reference!r} → {hypothesis!r} en reçoit le type."
                )
    return loaded


@cache
def load_error_types() -> ErrorTypes:
    """Les règles livrées (``error_types.yaml``), vérifiées une fois."""
    text = resources.files("cinoc.app").joinpath("error_types.yaml").read_text("utf-8")
    return parse_error_types(text)


def _types(rules: ErrorTypes, reference: str, hypothesis: str) -> set[str]:
    """Les types d'une paire d'exemple, dont tout mot lu est tenu pour un mot réel."""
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


def _same(ignored: str | None, occurrence: Occurrence) -> bool:
    if ignored is None:
        return True
    fold = str.casefold if ignored == "case" else strip_diacritics
    reference, hypothesis = fold(occurrence.reference), fold(occurrence.hypothesis)
    return reference == hypothesis != ""


def _full(pattern: str | None, text: str) -> bool:
    return pattern is None or re.fullmatch(pattern, text) is not None


__all__ = [
    "NATURES",
    "OTHER",
    "ErrorType",
    "ErrorTypeError",
    "ErrorTypes",
    "Nature",
    "load_error_types",
    "parse_error_types",
]
