"""Juger des erreurs par lot (couche 6) : un statut du carnet sur chaque occurrence
d'une sélection de l'index.

Une personne trie les erreurs, regarde, et tranche un groupe entier : « VT fausse »,
« tolérable », « confirmé »… Chaque occurrence reçoit sa note au carnet, datée et
signée comme une note écrite une à une (``notebook``) ; aucun chiffre du banc ne
change. ``error_rates`` sait ensuite recalculer un taux sans ce qui a été jugé.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from cinoc.app.error_index import ErrorIndexError
from cinoc.app.error_search import OccurrenceQuery, OccurrenceRow, every_occurrence
from cinoc.app.notebook import NoteInput, Status, add_notes


class Place(BaseModel):
    """Une occurrence comptée, désignée comme l'index la range."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    view: str
    pipeline: str
    document: str
    rank: int = Field(ge=0)


class Judgement(BaseModel):
    """Le même avis sur plusieurs occurrences."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Status
    author: str = Field(min_length=1, max_length=80)
    text: str = Field(default="", max_length=4000)
    places: tuple[Place, ...] = Field(min_length=1, max_length=500)


def judge_selection(
    result_path: Path,
    query: OccurrenceQuery,
    *,
    status: Status,
    author: str,
    text: str = "",
) -> int:
    """Pose ``status`` sur **toutes** les occurrences que ``query`` choisit, et rend
    leur nombre. Une sélection qui ne choisit que des vues ou des chaînes est refusée :
    elle jugerait toutes leurs erreurs. Une différence tolérée n'est pas une erreur :
    elle ne se juge pas."""
    if query.tolerated:
        raise ErrorIndexError("une différence tolérée n'est pas comptée, ni jugée.")
    chosen = query.model_dump(
        exclude={"view", "pipelines", "unjudged", "order", "limit", "offset"},
        exclude_defaults=True,
    )
    if not chosen:
        raise ErrorIndexError(
            "aucun filtre : ce jugement porterait sur toutes les erreurs."
        )
    return _write(
        result_path, every_occurrence(result_path, query), status, author, text
    )


def judge_places(result_path: Path, judgement: Judgement) -> int:
    """Pose un avis sur des occurrences nommées ; une seule inconnue de l'index,
    aucune n'est jugée."""
    wanted = dict.fromkeys(judgement.places)
    rows = {
        Place(view=r.view, pipeline=r.pipeline, document=r.document, rank=r.rank): r
        for view, pipeline in dict.fromkeys((p.view, p.pipeline) for p in wanted)
        for r in every_occurrence(
            result_path,
            OccurrenceQuery(
                view=view,
                pipelines=(pipeline,),
                documents=tuple(
                    dict.fromkeys(
                        p.document
                        for p in wanted
                        if (p.view, p.pipeline) == (view, pipeline)
                    )
                ),
            ),
        )
    }
    if unknown := [place for place in wanted if place not in rows]:
        raise ErrorIndexError(f"occurrence absente de l'index : {unknown[0]}.")
    return _write(
        result_path,
        [rows[place] for place in wanted],
        judgement.status,
        judgement.author,
        judgement.text,
    )


def _write(
    result_path: Path,
    rows: Sequence[OccurrenceRow],
    status: Status,
    author: str,
    text: str,
) -> int:
    if not rows:
        raise ErrorIndexError("aucune occurrence ne répond à ces filtres.")
    notes = [
        NoteInput(
            author=author,
            document=row.document,
            view=row.view,
            pipeline=row.pipeline,
            rank=row.rank,
            line=row.line,
            status=status,
            text=text,
        )
        for row in rows
    ]
    return len(add_notes(result_path, notes, author_kind="person"))


__all__ = ["Judgement", "Place", "judge_places", "judge_selection"]
