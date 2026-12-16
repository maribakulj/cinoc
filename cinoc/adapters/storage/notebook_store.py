"""``NotebookStore`` — le carnet de revue d'un run, en SQLite (couche 5).

Un fichier voisin du ``RunResult`` (``<run>.carnet.sqlite``), **en ajout
seul** : une note ne se modifie ni ne s'efface ; un statut qui change est une
note de plus, et l'histoire d'une page se relit entière. Le store ne connaît
que des enregistrements primitifs : les règles (qui peut poser quel statut, ce
qu'une note d'agent doit citer) vivent en couche ``app`` (``app/notebook.py``).

**Aucune mesure ne lit le carnet** (G5, ``PLAN_STATION.md``) : un garde-fou
d'import le vérifie. Le carnet dit ce que des personnes et des agents pensent
d'un run ; il ne change aucun de ses chiffres.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from contextlib import closing
from dataclasses import astuple, dataclass, fields
from pathlib import Path

from cinoc.domain.errors import CinocError

_SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL, author_kind TEXT NOT NULL, author TEXT NOT NULL,
    document TEXT NOT NULL, view TEXT, pipeline TEXT,
    rank INTEGER, line INTEGER, status TEXT, text TEXT NOT NULL,
    evidence TEXT NOT NULL, answers INTEGER, verdict TEXT, result TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS notes_document ON notes (document);
"""


class NotebookStoreError(CinocError):
    """Carnet illisible."""


@dataclass(frozen=True)
class NoteRecord:
    """Une note telle qu'elle est rangée (``evidence`` : JSON)."""

    at: str
    author_kind: str
    author: str
    document: str
    view: str | None
    pipeline: str | None
    rank: int | None
    line: int | None
    status: str | None
    text: str
    evidence: str
    answers: int | None
    verdict: str | None
    #: L'empreinte du ``RunResult`` sur lequel la note a été écrite.
    result: str


_COLUMNS = tuple(f.name for f in fields(NoteRecord))


class NotebookStore:
    """Un carnet : y ajouter une note, relire les notes dans leur ordre."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def extend(self, records: Sequence[NoteRecord]) -> tuple[int, ...]:
        """Ajoute ``records`` d'un seul geste (toutes, ou aucune) et rend leurs
        numéros (croissants, jamais réutilisés)."""
        statement = (
            f"INSERT INTO notes ({', '.join(_COLUMNS)}) "
            f"VALUES ({', '.join('?' for _ in _COLUMNS)})"
        )
        with closing(self._connect()) as connection, connection:
            return tuple(
                int(connection.execute(statement, astuple(record)).lastrowid or 0)
                for record in records
            )

    def notes(self, document: str | None = None) -> tuple[tuple[int, NoteRecord], ...]:
        """Les notes (toutes, ou d'un document), dans l'ordre où elles ont été
        écrites."""
        if not self.path.is_file():
            return ()
        where, params = ("WHERE document = ?", (document,)) if document else ("", ())
        with closing(self._connect()) as connection:
            rows = connection.execute(
                f"SELECT id, {', '.join(_COLUMNS)} FROM notes {where} ORDER BY id",
                params,
            ).fetchall()
        return tuple((int(row[0]), NoteRecord(*row[1:])) for row in rows)

    def _connect(self) -> sqlite3.Connection:
        try:
            connection = sqlite3.connect(self.path)
            connection.executescript(_SCHEMA)
            columns = {row[1] for row in connection.execute("PRAGMA table_info(notes)")}
            if "result" not in columns:
                # Carnet d'avant D-418 : ses notes restent lisibles, mais rien ne dit
                # sur quel résultat elles portent.
                connection.execute(
                    "ALTER TABLE notes ADD COLUMN result TEXT NOT NULL DEFAULT ''"
                )
                connection.commit()
        except sqlite3.DatabaseError as exc:
            raise NotebookStoreError(
                f"carnet illisible : {self.path.name} ({exc})"
            ) from exc
        return connection


__all__ = ["NoteRecord", "NotebookStore", "NotebookStoreError"]
