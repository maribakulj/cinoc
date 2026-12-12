"""Le carnet de revue d'un run (couche 6) : statuts, notes et constats d'agent.

Une personne relit un run page par page ; un agent aussi. Le carnet garde ce
que chacun en dit, **à côté** du run (``<run>.carnet.sqlite``), en ajout seul —
et ne change aucun chiffre (G5).

Les règles, une seule fois ici, pour tous les transports (CLI, web, MCP) :

- **La VT ne change pas en silence** (G7) : un agent **propose** (« à voir »,
  « tolérable », « VT suspecte », « à resegmenter ») ; « confirmé » et « VT
  fausse » sont réservés aux personnes, et refusés à un agent en le disant.
- **Un constat d'agent cite ses preuves** : au moins une (document, et selon
  le cas vue, pipeline, ligne, occurrence). Une note d'agent sans preuve est
  refusée.
- **Une personne tranche un constat** : un verdict (« juste », « faux »)
  répond à une note d'agent existante ; un agent ne juge pas.
- Les noms cités (document, vue, pipeline) sont ceux du run : un nom inconnu
  est refusé en le nommant, jamais rangé comme une page fantôme.
- **Une note porte sur un résultat** (D-418) : elle en garde l'empreinte. Si le
  fichier du run en est un autre depuis, elle reste lisible mais se dit d'un autre
  résultat (``stale``), et un constat ainsi dépassé ne se juge plus.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cinoc.adapters.storage.notebook_store import NotebookStore, NoteRecord
from cinoc.app.results import load_run_result, result_digest
from cinoc.domain.errors import CinocError
from cinoc.domain.run import utcnow

Status = Literal[
    "a_voir", "confirme", "tolerable", "vt_suspecte", "vt_fausse", "a_resegmenter"
]
#: Les statuts dans leur ordre d'affichage.
STATUSES: tuple[Status, ...] = (
    "a_voir",
    "confirme",
    "tolerable",
    "vt_suspecte",
    "vt_fausse",
    "a_resegmenter",
)
#: Ce qu'un agent ne pose jamais : ils tranchent sur la VT ou sur l'erreur (G7).
PERSON_ONLY: frozenset[str] = frozenset({"confirme", "vt_fausse"})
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
    #: L'empreinte du ``RunResult`` sur lequel elle a été écrite.
    result: str
    #: Le fichier du run en est un autre depuis.
    stale: bool


def notebook_path_for(result_path: Path) -> Path:
    """Le carnet d'un run : à côté de son ``RunResult``."""
    return result_path.with_name(f"{result_path.stem}.carnet.sqlite")


def add_note(result_path: Path, note: NoteInput, *, author_kind: AuthorKind) -> Note:
    """Ajoute ``note`` au carnet du run, après en avoir vérifié les règles."""
    _check(result_path, note, author_kind)
    record = NoteRecord(
        at=utcnow().isoformat(timespec="seconds"),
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
        result=result_digest(result_path),
    )
    number = NotebookStore(notebook_path_for(result_path)).append(record)
    return _note(number, record, record.result)


def list_notes(result_path: Path, document: str | None = None) -> tuple[Note, ...]:
    """Les notes du carnet (d'un document, ou toutes), dans l'ordre écrit."""
    store = NotebookStore(notebook_path_for(result_path))
    if not (notes := store.notes(document)):
        return ()
    current = result_digest(result_path)
    return tuple(_note(number, record, current) for number, record in notes)


def _check(result_path: Path, note: NoteInput, author_kind: AuthorKind) -> None:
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
    result = load_run_result(result_path)
    documents = {d.document_id for d in result.documents}
    views = {d.view for d in result.documents}
    pipelines = {d.pipeline for d in result.documents}
    cited_places: list[NoteInput | Evidence] = [note, *note.evidence]
    for cited in cited_places:
        if cited.document not in documents:
            raise NotebookError(f"document {cited.document!r} absent du run.")
        if cited.view is not None and cited.view not in views:
            raise NotebookError(f"vue {cited.view!r} absente du run.")
        if cited.pipeline is not None and cited.pipeline not in pipelines:
            raise NotebookError(f"pipeline {cited.pipeline!r} absent du run.")


def _note(number: int, record: NoteRecord, current: str) -> Note:
    fields = record.__dict__ | {"evidence": tuple(json.loads(record.evidence))}
    return Note(id=number, stale=record.result != current, **fields)


__all__ = [
    "PERSON_ONLY",
    "STATUSES",
    "AuthorKind",
    "Evidence",
    "Note",
    "NoteInput",
    "NotebookError",
    "Status",
    "Verdict",
    "add_note",
    "list_notes",
    "notebook_path_for",
]
