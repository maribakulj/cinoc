"""Occurrences d'erreurs d'un document (couche 3) : chaque édition comptée,
à sa place.

Une statistique ``EditCounts`` dit **combien** (S, D, I) ; une occurrence dit
**où** et **quoi** : un bloc contigu d'éditions entre deux caractères justes de
l'alignement canonique (``_alignment.canonical_path``), avec le texte de la
référence et celui de la sortie qu'il recouvre.

**Ce module ne compte rien de neuf.** Les occurrences d'un document sont tirées
du chemin qui fonde la statistique publiée : leurs S, D et I **somment
exactement** aux comptes de la métrique (:func:`check_counts`), et l'index qui
les range refuse un document où ce n'est pas le cas — l'index ne contredit
jamais le banc.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cinoc.evaluation._alignment import PathStep, canonical_path
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.statistics import EditCounts, ErrorCounts

#: Ce qu'un bloc d'éditions contient : un seul type d'édition, ou plusieurs.
OccurrenceKind = Literal["substitution", "deletion", "insertion", "mixed"]

_KINDS: tuple[tuple[str, OccurrenceKind], ...] = (
    ("replace", "substitution"),
    ("delete", "deletion"),
    ("insert", "insertion"),
)

#: Caractères de contexte gardés de chaque côté d'une occurrence (référence).
CONTEXT_CHARS = 20


class Occurrence(BaseModel):
    """Un bloc contigu d'éditions de l'alignement canonique d'un document.

    ``ref_start``/``ref_end`` et ``hyp_start``/``hyp_end`` : les intervalles
    (demi-ouverts, en caractères **normalisés par la vue**) qu'il recouvre de
    chaque côté ; une insertion pure a un intervalle de référence vide, une
    suppression pure un intervalle de sortie vide."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rank: int = Field(ge=0)
    kind: OccurrenceKind
    substitutions: int = Field(ge=0)
    deletions: int = Field(ge=0)
    insertions: int = Field(ge=0)
    ref_start: int = Field(ge=0)
    ref_end: int = Field(ge=0)
    hyp_start: int = Field(ge=0)
    hyp_end: int = Field(ge=0)
    reference: str
    hypothesis: str
    #: Le texte de la référence juste avant et juste après, pour lire l'erreur.
    before: str
    after: str


def occurrences(reference: str, hypothesis: str) -> tuple[Occurrence, ...]:
    """Les blocs d'éditions de l'alignement canonique, dans l'ordre du texte."""
    found: list[Occurrence] = []
    block: list[PathStep] = []
    for step in (*canonical_path(reference, hypothesis), None):
        if step is not None and step[0] != "equal":
            block.append(step)
        elif block:
            found.append(_occurrence(len(found), block, reference, hypothesis))
            block = []
    return tuple(found)


def _occurrence(
    rank: int, block: Sequence[PathStep], reference: str, hypothesis: str
) -> Occurrence:
    ref_rows = [i for tag, i, _ in block if tag != "insert"]
    hyp_rows = [j for tag, _, j in block if tag != "delete"]
    _, first_i, first_j = block[0]
    ref_start = ref_rows[0] if ref_rows else first_i
    ref_end = ref_rows[-1] + 1 if ref_rows else first_i
    hyp_start = hyp_rows[0] if hyp_rows else first_j
    hyp_end = hyp_rows[-1] + 1 if hyp_rows else first_j
    counts = {
        tag: sum(1 for t, _, _ in block if t == tag)
        for tag in ("replace", "delete", "insert")
    }
    kinds: list[OccurrenceKind] = [kind for tag, kind in _KINDS if counts[tag]]
    return Occurrence(
        rank=rank,
        kind=kinds[0] if len(kinds) == 1 else "mixed",
        substitutions=counts["replace"],
        deletions=counts["delete"],
        insertions=counts["insert"],
        ref_start=ref_start,
        ref_end=ref_end,
        hyp_start=hyp_start,
        hyp_end=hyp_end,
        reference=reference[ref_start:ref_end],
        hypothesis=hypothesis[hyp_start:hyp_end],
        before=reference[max(0, ref_start - CONTEXT_CHARS) : ref_start],
        after=reference[ref_end : ref_end + CONTEXT_CHARS],
    )


def tolerated(
    raw_reference: str, raw_hypothesis: str, fold: Callable[[str], str]
) -> tuple[Occurrence, ...]:
    """Les différences que la normalisation ``fold`` (le profil de la vue)
    **replie** : les blocs d'éditions des textes **bruts** dont les deux côtés
    deviennent égaux une fois normalisés (« ſ » lu « s » sous un profil qui
    plie le s long). Positions en caractères des textes bruts.

    Elles ne sont **jamais** comptées (G4) : la statistique les ignore, et
    l'index les range à part. Un bloc qui mêle une différence repliée et une
    vraie erreur n'est pas toléré : la vraie erreur est dans les occurrences."""
    return tuple(
        occurrence
        for occurrence in occurrences(raw_reference, raw_hypothesis)
        if fold(occurrence.reference) == fold(occurrence.hypothesis)
    )


def line_starts(
    raw_reference: str, fold: Callable[[str], str]
) -> tuple[int, ...] | None:
    """Le début de chaque ligne de la référence dans le texte **normalisé** que
    compare la métrique, ou ``None`` si la normalisation ne se fait pas ligne
    à ligne (un profil qui fusionne les lignes, une césure recollée) : la
    ligne d'une occurrence n'est alors pas devinée.

    La normalisation est prise ligne à ligne, puis recollée par le séparateur
    que le profil donne aux fins de ligne ; la localisation n'existe que si ce
    recollement redonne **exactement** le texte normalisé entier."""
    whole = fold(raw_reference)
    lines = [fold(line) for line in raw_reference.split("\n")]
    for separator in ("\n", " ", ""):
        if separator.join(lines) == whole:
            starts, at = [], 0
            for line in lines:
                starts.append(at)
                at += len(line) + len(separator)
            return tuple(starts)
    return None


def check_counts(
    found: Sequence[Occurrence], published: EditCounts | ErrorCounts
) -> None:
    """Refuse des occurrences dont les comptes ne retombent pas **exactement**
    sur la statistique publiée (``EvaluationError``) : (S, D, I), ou leur somme
    pour une métrique qui ne publie que son nombre d'erreurs."""
    totals = (
        sum(o.substitutions for o in found),
        sum(o.deletions for o in found),
        sum(o.insertions for o in found),
    )
    if isinstance(published, ErrorCounts):
        if sum(totals) != published.errors:
            raise EvaluationError(
                f"occurrences S + D + I = {sum(totals)}, erreurs publiées = "
                f"{published.errors} : l'index contredirait le banc."
            )
        return
    expected = (published.substitutions, published.deletions, published.insertions)
    if totals != expected:
        raise EvaluationError(
            f"occurrences (S, D, I) = {totals}, statistique publiée = {expected} : "
            "l'index contredirait le banc."
        )


__all__ = [
    "CONTEXT_CHARS",
    "Occurrence",
    "OccurrenceKind",
    "check_counts",
    "line_starts",
    "occurrences",
    "tolerated",
]
