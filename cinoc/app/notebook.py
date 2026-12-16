"""Le carnet de revue d'un run (couche 6) : statuts, notes et constats d'agent.

Une personne relit un run page par page ; un agent aussi. Le carnet garde ce
que chacun en dit, **à côté** du run (``<run>.carnet.sqlite``), en ajout seul —
et ne change aucun chiffre (G5).

Le même carnet note une **inspection** (``app.inspection``, D-422) : des découpages
regardés sans vérité terrain. Ses vues sont les découpages, et ses statuts disent si
un découpage peut servir de base à une VT : « découpage bon », réservé aux personnes,
« à resegmenter », « à voir ».

Les règles, une seule fois ici, pour tous les transports (CLI, web, MCP) :

- **La VT ne change pas en silence** (G7) : un agent **propose** (« à voir »,
  « tolérable », « VT suspecte », « à resegmenter ») ; « confirmé » et « VT
  fausse » sont réservés aux personnes, et refusés à un agent en le disant.
- **Un constat d'agent cite ses preuves** : au moins une (document, et selon
  le cas vue, pipeline, ligne, occurrence). Une note d'agent sans preuve est
  refusée.
- **Une personne tranche un constat** : un verdict (« juste », « faux »)
  répond à une note d'agent existante ; un agent ne juge pas.
- Les noms cités (document, vue, pipeline) sont ceux du run ou de l'inspection : un
  nom inconnu est refusé en le nommant, jamais rangé comme une page fantôme ; un
  statut d'une autre sorte de carnet aussi.
- **Une note porte sur un résultat** (D-418) : elle en garde l'empreinte. Si le
  fichier du run en est un autre depuis, elle reste lisible mais se dit d'un autre
  résultat (``stale``), et un constat ainsi dépassé ne se juge plus.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cinoc.adapters.storage.notebook_store import NotebookStore, NoteRecord
from cinoc.app.inspection import load_inspection
from cinoc.app.results import load_run_result, result_digest
from cinoc.domain.errors import CinocError
from cinoc.domain.run import utcnow

Status = Literal[
    "a_voir",
    "confirme",
    "tolerable",
    "vt_suspecte",
    "vt_fausse",
    "a_resegmenter",
    "decoupage_bon",
]
#: Les statuts du carnet d'un run, dans leur ordre d'affichage.
RUN_STATUSES: tuple[Status, ...] = (
    "a_voir",
    "confirme",
    "tolerable",
    "vt_suspecte",
    "vt_fausse",
    "a_resegmenter",
)
#: Ceux du carnet d'une inspection : un découpage est bon pour une VT, ou à refaire.
INSPECTION_STATUSES: tuple[Status, ...] = ("a_voir", "decoupage_bon", "a_resegmenter")
#: Tous les statuts.
STATUSES: tuple[Status, ...] = (*RUN_STATUSES, "decoupage_bon")
#: Ce qu'un agent ne pose jamais : ils tranchent sur la VT ou sur l'erreur (G7).
#: Valider un découpage, c'est en faire la base d'une VT : une personne le fait.
PERSON_ONLY: frozenset[str] = frozenset({"confirme", "vt_fausse", "decoupage_bon"})
#: Les statuts qui demandent une suite : regarder, trancher la VT, redécouper.
TO_DO: frozenset[str] = frozenset({"a_voir", "vt_suspecte", "a_resegmenter"})
Verdict = Literal["juste", "faux"]
AuthorKind = Literal["person", "agent"]


class NotebookError(CinocError):
    """Note refusée : ses raisons sont dites."""


class Evidence(BaseModel):
    """Une preuve citée : un document, et ce qui y désigne l'endroit."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document: str = Field(min_length=1, max_length=512)
    view: str | None = None
    pipeline: str | None = None
    line: int | None = Field(default=None, ge=1)
    rank: int | None = Field(default=None, ge=0)


class NoteInput(BaseModel):
    """Une note à écrire. ``document`` (et vue, pipeline, ligne, occurrence)
    disent sur quoi elle porte ; ``answers`` + ``verdict`` tranchent un
    constat."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    author: str = Field(min_length=1, max_length=80)
    document: str = Field(min_length=1, max_length=512)
    view: str | None = None
    pipeline: str | None = None
    rank: int | None = Field(default=None, ge=0)
    line: int | None = Field(default=None, ge=1)
    status: Status | None = None
    text: str = Field(default="", max_length=4000)
    evidence: tuple[Evidence, ...] = Field(default=(), max_length=20)
    answers: int | None = Field(default=None, ge=1)
    verdict: Verdict | None = None


class Note(NoteInput):
    """Une note du carnet, numérotée et datée."""

    id: int
    at: str
    author_kind: AuthorKind
    #: L'empreinte du ``RunResult`` (ou de l'inspection) sur lequel elle a été écrite.
    result: str
    #: Le fichier noté en est un autre depuis.
    stale: bool


def notebook_path_for(result_path: Path) -> Path:
    """Le carnet d'un run : à côté de son ``RunResult`` (d'une inspection : à côté
    de son fichier)."""
    return result_path.with_name(f"{result_path.stem}.carnet.sqlite")


@dataclass(frozen=True)
class _Subject:
    """Ce que le carnet note : les noms qu'une note peut citer, ses statuts."""

    documents: frozenset[str]
    views: frozenset[str]
    pipelines: frozenset[str]
    statuses: tuple[Status, ...]
    kind: str


def _subject(path: Path) -> _Subject:
    inspection = load_inspection(path)
    if inspection is not None:
        return _Subject(
            frozenset(p.document_id for p in inspection.pages),
            frozenset(inspection.views),
            frozenset(),
            INSPECTION_STATUSES,
            "de l'inspection",
        )
    result = load_run_result(path)
    return _Subject(
        frozenset(d.document_id for d in result.documents),
        frozenset(d.view for d in result.documents),
        frozenset(d.pipeline for d in result.documents),
        RUN_STATUSES,
        "du run",
    )


def add_note(result_path: Path, note: NoteInput, *, author_kind: AuthorKind) -> Note:
    """Ajoute ``note`` au carnet du run, après en avoir vérifié les règles."""
    return add_notes(result_path, (note,), author_kind=author_kind)[0]


def add_notes(
    result_path: Path, notes: Sequence[NoteInput], *, author_kind: AuthorKind
) -> tuple[Note, ...]:
    """Ajoute ``notes`` d'un seul geste : une seule refusée, aucune n'est écrite."""
    subject = _subject(result_path)
    for note in notes:
        _check(result_path, note, author_kind, subject)
    at, digest = utcnow().isoformat(timespec="seconds"), result_digest(result_path)
    records = [
        NoteRecord(
            at=at,
            author_kind=author_kind,
            author=note.author,
            document=note.document,
            view=note.view,
            pipeline=note.pipeline,
            rank=note.rank,
            line=note.line,
            status=note.status,
            text=note.text,
            evidence=json.dumps([e.model_dump() for e in note.evidence]),
            answers=note.answers,
            verdict=note.verdict,
            result=digest,
        )
        for note in notes
    ]
    numbers = NotebookStore(notebook_path_for(result_path)).extend(records)
    return tuple(
        _note(number, record, digest)
        for number, record in zip(numbers, records, strict=True)
    )


def judged_occurrences(
    result_path: Path, statuses: Collection[Status]
) -> tuple[tuple[str, str, str, int], ...]:
    """Les occurrences (vue, pipeline, document, rang) dont le dernier statut est
    l'un de ``statuses``."""
    return tuple(
        place
        for place, status in occurrence_statuses(result_path).items()
        if status in statuses
    )


def occurrence_statuses(result_path: Path) -> dict[tuple[str, str, str, int], Status]:
    """Occurrence (vue, pipeline, document, rang) → le dernier statut posé par une
    **personne**, sur **ce** résultat."""
    last: dict[tuple[str, str, str, int], Status] = {}
    for note in list_notes(result_path):
        if (
            note.author_kind == "person"
            and not note.stale
            and note.view is not None
            and note.pipeline is not None
            and note.rank is not None
            and note.status is not None
        ):
            last[(note.view, note.pipeline, note.document, note.rank)] = note.status
    return last


def list_notes(result_path: Path, document: str | None = None) -> tuple[Note, ...]:
    """Les notes du carnet (d'un document, ou toutes), dans l'ordre écrit."""
    store = NotebookStore(notebook_path_for(result_path))
    if not (notes := store.notes(document)):
        return ()
    current = result_digest(result_path)
    return tuple(_note(number, record, current) for number, record in notes)


@dataclass(frozen=True)
class PageReview:
    """Où en est la relecture d'un document : le dernier avis posé sur la page, et
    ce qui y attend encore une personne."""

    #: Le dernier statut porté sur la page entière : celui d'une personne, sinon
    #: celui qu'un agent propose.
    status: Status | None
    #: Endroits dont le dernier statut demande une suite, et constats d'agent que
    #: personne n'a tranchés.
    pending: int


def page_reviews(result_path: Path) -> dict[str, PageReview]:
    """L'état de relecture de chaque document noté, lu sur les notes qui portent
    sur **ce** résultat ; un document sans note n'y est pas."""
    by_document: dict[str, list[Note]] = {}
    for note in list_notes(result_path):
        if not note.stale:
            by_document.setdefault(note.document, []).append(note)
    return {d: _review(notes) for d, notes in by_document.items()}


def _review(notes: list[Note]) -> PageReview:
    judged = {note.answers for note in notes if note.answers is not None}
    proposed: Status | None = None
    places: dict[tuple[object, ...], Status] = {}
    findings = 0
    for note in notes:
        if note.answers is not None:
            continue
        whole = note.line is None and note.rank is None
        if note.author_kind == "agent":
            findings += note.id not in judged
            if whole and note.status is not None:
                proposed = note.status
        elif note.status is not None:
            place = () if whole else (note.view, note.pipeline, note.line, note.rank)
            places[place] = note.status
    return PageReview(
        status=places.get((), proposed),
        pending=findings + sum(status in TO_DO for status in places.values()),
    )


def _check(
    result_path: Path, note: NoteInput, author_kind: AuthorKind, subject: _Subject
) -> None:
    if not (note.status or note.text.strip() or note.verdict):
        raise NotebookError(
            "une note dit quelque chose : un statut, un texte ou un verdict."
        )
    if author_kind == "agent":
        if note.status in PERSON_ONLY:
            raise NotebookError(
                f"le statut {note.status!r} est réservé aux personnes : un agent "
                "propose (« à voir », « tolérable », « VT suspecte », « à "
                "resegmenter »), une personne tranche."
            )
        if note.verdict is not None:
            raise NotebookError(
                "un agent ne juge pas un constat : une personne le fait."
            )
        if not note.evidence:
            raise NotebookError(
                "un constat d'agent cite ses preuves (document, et vue, pipeline, "
                "ligne ou occurrence)."
            )
    if (note.verdict is None) != (note.answers is None):
        raise NotebookError(
            "un verdict répond à un constat : « answers » et « verdict » vont ensemble."
        )
    if note.answers is not None:
        answered = {n.id: n for n in list_notes(result_path)}.get(note.answers)
        if answered is None or answered.author_kind != "agent":
            raise NotebookError(f"la note {note.answers} n'est pas un constat d'agent.")
        if answered.document != note.document:
            raise NotebookError(
                f"la note {note.answers} porte sur {answered.document!r}, pas sur "
                f"{note.document!r}."
            )
        if answered.stale:
            raise NotebookError(
                f"la note {note.answers} porte sur un autre résultat : le run a été "
                "remplacé depuis."
            )
    if note.status is not None and note.status not in subject.statuses:
        raise NotebookError(
            f"le statut {note.status!r} n'est pas un statut {subject.kind} : "
            + ", ".join(subject.statuses)
            + "."
        )
    cited_places: list[NoteInput | Evidence] = [note, *note.evidence]
    for cited in cited_places:
        if cited.document not in subject.documents:
            raise NotebookError(f"document {cited.document!r} absent {subject.kind}.")
        if cited.view is not None and cited.view not in subject.views:
            raise NotebookError(f"vue {cited.view!r} absente {subject.kind}.")
        if cited.pipeline is not None and cited.pipeline not in subject.pipelines:
            raise NotebookError(f"pipeline {cited.pipeline!r} absent {subject.kind}.")


def _note(number: int, record: NoteRecord, current: str) -> Note:
    fields = record.__dict__ | {"evidence": tuple(json.loads(record.evidence))}
    return Note(id=number, stale=record.result != current, **fields)


__all__ = [
    "INSPECTION_STATUSES",
    "PERSON_ONLY",
    "RUN_STATUSES",
    "STATUSES",
    "TO_DO",
    "AuthorKind",
    "Evidence",
    "Note",
    "NoteInput",
    "NotebookError",
    "PageReview",
    "Status",
    "Verdict",
    "add_note",
    "add_notes",
    "judged_occurrences",
    "occurrence_statuses",
    "list_notes",
    "notebook_path_for",
    "page_reviews",
]
