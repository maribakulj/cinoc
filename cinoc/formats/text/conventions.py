"""Les conventions d'écriture : des classes d'équivalence nommées, en données.

Une convention replie des **formes** (les variantes d'un même signe) vers une
forme **canonique** : ``’`` et ``ʼ`` vers ``'``, ``ſ`` vers ``s``, un trait
d'union de fin de ligne vers rien. Elles vivent dans ``conventions.yaml`` ;
les profils de normalisation intégrés en bâtissent leur table diplomatique
(``convention_table``) et les types d'erreurs ``nature: convention`` les nomment
(D-449). Une écriture n'est donc décrite qu'une fois.

**Une convention sans exemple, ou dont un exemple échoue, ne se charge pas**,
comme une règle d'``error_types.yaml``. Exemple positif : une paire de textes
différents que cette seule convention rend égaux. Exemple négatif : une paire
qu'elle laisse différente. Ils sont rejoués au chargement et par les tests.

Le fichier est livré avec le paquet et fait confiance : ``yaml.safe_load`` suffit
(l'entrée d'un tiers passe par ``safe_load_yaml``, cf. ``NormalizationProfile``).
Un profil sur mesure et la déclaration ``transcription:`` d'un corpus ne sont pas
ici (K3b).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import cache
from importlib import resources
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from cinoc.domain.errors import FormatError

Scope = Literal["character", "spacing"]
SCOPES: tuple[Scope, ...] = ("character", "spacing")

_ID = re.compile(r"[a-z][a-z0-9_]*")


class ConventionError(FormatError):
    """Une convention invalide, sans exemple, ou dont un exemple échoue ; un
    identifiant inconnu ; deux conventions qui replient une forme vers deux
    formes canoniques."""


def substitute(text: str, table: dict[str, str]) -> str:
    """Substitution simultanée en un seul passage (clé la plus longue d'abord) :
    aucune cascade possible, quelle que soit la table."""
    if not table:
        return text
    keys = sorted(table, key=len, reverse=True)
    pattern = re.compile("|".join(re.escape(k) for k in keys))
    return pattern.sub(lambda m: table[m.group(0)], text)


class Examples(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    #: Paires (a, b), différentes, que la convention rend égales.
    positive: tuple[tuple[str, str], ...] = Field(min_length=1)
    #: Paires (a, b) que la convention laisse différentes.
    negative: tuple[tuple[str, str], ...] = Field(min_length=1)


class Convention(BaseModel):
    """Une classe d'équivalence : ses formes, sa forme canonique, sa portée."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    labels: dict[str, str]
    scope: Scope
    forms: tuple[str, ...] = Field(min_length=1)
    #: Peut être vide (une coupure de fin de ligne recollée) ou une espace.
    canonical: str
    examples: Examples

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not _ID.fullmatch(value):
            raise ValueError(f"identifiant invalide : {value!r}")
        return value

    @field_validator("labels")
    @classmethod
    def _labels(cls, value: dict[str, str]) -> dict[str, str]:
        if set(value) != {"fr", "en"} or not all(v.strip() for v in value.values()):
            raise ValueError("libellés attendus : fr et en, non vides")
        return value

    @field_validator("forms")
    @classmethod
    def _forms(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not form for form in value) or len(set(value)) != len(value):
            raise ValueError("formes non vides et distinctes attendues")
        return value

    @property
    def table(self) -> dict[str, str]:
        """La substitution de la convention : chaque forme vers la canonique."""
        return {form: self.canonical for form in self.forms}


class Conventions(BaseModel):
    """Le jeu de conventions, dans l'ordre du fichier."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    items: tuple[Convention, ...]

    def get(self, convention_id: str) -> Convention:
        for item in self.items:
            if item.id == convention_id:
                return item
        known = ", ".join(i.id for i in self.items)
        raise ConventionError(
            f"convention inconnue : {convention_id!r}. Déclarées : {known}"
        )

    def table(self, *convention_ids: str) -> dict[str, str]:
        """La table diplomatique de ces conventions, réunies. Deux conventions
        qui replient la même forme vers deux formes canoniques se contredisent :
        refusé plutôt que laisser l'ordre trancher."""
        merged: dict[str, str] = {}
        for convention_id in convention_ids:
            for form, canonical in self.get(convention_id).table.items():
                if merged.setdefault(form, canonical) != canonical:
                    raise ConventionError(
                        f"conventions contradictoires pour {form!r} : "
                        f"{merged[form]!r} et {canonical!r} ({convention_id})"
                    )
        return merged


def parse_conventions(text: str) -> Conventions:
    """Valide un jeu de conventions et **rejoue** chaque exemple ; refuse en
    nommant la convention et l'exemple en défaut."""
    raw: Any = yaml.safe_load(text)
    if not isinstance(raw, list):
        raise ConventionError("conventions : une liste est attendue.")
    try:
        items = tuple(Convention.model_validate(item) for item in raw)
    except ValueError as exc:
        raise ConventionError(f"conventions : convention invalide : {exc}") from exc
    ids = [item.id for item in items]
    if len(set(ids)) != len(ids):
        raise ConventionError(f"conventions : identifiant en double dans {ids}.")
    for item in items:
        table = item.table
        for a, b in item.examples.positive:
            if a == b or substitute(a, table) != substitute(b, table):
                raise ConventionError(
                    f"convention {item.id!r} : l'exemple positif {a!r} ~ {b!r} "
                    "n'est pas rendu égal par elle seule."
                )
        for a, b in item.examples.negative:
            if substitute(a, table) == substitute(b, table):
                raise ConventionError(
                    f"convention {item.id!r} : l'exemple négatif {a!r} ~ {b!r} "
                    "est rendu égal par elle."
                )
    return Conventions(items=items)


@cache
def load_conventions() -> Conventions:
    """Les conventions livrées (``conventions.yaml``), vérifiées une fois."""
    text = (
        resources.files("cinoc.formats.text")
        .joinpath("conventions.yaml")
        .read_text("utf-8")
    )
    return parse_conventions(text)


def convention_table(*convention_ids: str) -> dict[str, str]:
    """La table diplomatique des conventions livrées ``convention_ids``."""
    return load_conventions().table(*convention_ids)


def check_declared_forms(declared: Mapping[str, str]) -> None:
    """Refuse une déclaration ``{convention: forme}`` dont l'identifiant est
    inconnu ou dont la forme n'est ni l'une des ``forms`` de la convention ni sa
    forme canonique (une VT « déclare » une des écritures que la convention
    réunit, pas une autre)."""
    conventions = load_conventions()
    for convention_id, form in declared.items():
        convention = conventions.get(convention_id)
        allowed = (*convention.forms, convention.canonical)
        if form not in allowed:
            shown = ", ".join(repr(f) for f in allowed)
            raise ConventionError(
                f"convention {convention_id!r} : la forme {form!r} n'en est pas "
                f"une ; formes admises : {shown}."
            )


__all__ = [
    "SCOPES",
    "Convention",
    "ConventionError",
    "Conventions",
    "check_declared_forms",
    "convention_table",
    "load_conventions",
    "parse_conventions",
    "substitute",
]
