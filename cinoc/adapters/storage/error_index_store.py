"""``ErrorIndexStore`` — l'index des occurrences d'erreurs d'un run, en SQLite
(couche 5).

Le rapport autonome plafonne ce qu'il embarque ; l'index n'a pas de plafond :
chaque édition de chaque page, sous chaque pipeline et chaque vue, cherchable et
groupable. Le store ne connaît que des **enregistrements primitifs**
(``UnitRecord``, ``OccurrenceRecord``) : c'est la couche ``app``
(``app/error_index.py``) qui les tire d'un ``RunResult`` et des textes notés, et
qui vérifie qu'ils retombent sur ses statistiques (D-406).

**Aucun SQL ne vient de l'appelant.** Une recherche est un ``OccurrenceFilter``
typé ; le store en fait une requête paramétrée. Un agent ne peut ni écrire dans
l'index ni lui faire exécuter autre chose qu'une lecture.

**Écriture atomique.** L'index s'écrit dans un fichier voisin puis remplace
l'ancien d'un seul geste : une construction interrompue ne laisse jamais un
index à moitié écrit qu'on lirait comme complet.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable, Mapping
from contextlib import closing
from dataclasses import astuple, dataclass, fields, replace
from pathlib import Path
from typing import Any, Literal

from cinoc.adapters.storage.structure_index_store import (
    STRUCTURE_SCHEMA,
    LineEventRecord,
    ZoneRecord,
    write_structure,
)
from cinoc.domain.errors import CinocError

_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE units (
    view TEXT NOT NULL, pipeline TEXT NOT NULL, document TEXT NOT NULL,
    observation_id TEXT, substitutions INTEGER NOT NULL,
    deletions INTEGER NOT NULL, insertions INTEGER NOT NULL,
    reference_length INTEGER NOT NULL, lines_located INTEGER NOT NULL,
    lines_on_image INTEGER NOT NULL,
    PRIMARY KEY (view, pipeline, document)
);
CREATE TABLE texts (
    view TEXT NOT NULL, pipeline TEXT NOT NULL, document TEXT NOT NULL,
    reference TEXT NOT NULL, hypothesis TEXT NOT NULL, spans TEXT NOT NULL,
    PRIMARY KEY (view, pipeline, document)
);
CREATE TABLE pages (
    document TEXT PRIMARY KEY, width INTEGER NOT NULL, height INTEGER NOT NULL
);
CREATE TABLE lines (
    document TEXT NOT NULL, line INTEGER NOT NULL,
    x0 INTEGER NOT NULL, y0 INTEGER NOT NULL,
    x1 INTEGER NOT NULL, y1 INTEGER NOT NULL,
    PRIMARY KEY (document, line)
);
CREATE TABLE occurrences ({occurrence});
CREATE INDEX occurrences_pair ON occurrences (view, reference, hypothesis);
CREATE INDEX occurrences_kind ON occurrences (view, kind);
CREATE INDEX occurrences_type ON occurrences (view, error_type);
CREATE INDEX occurrences_place ON occurrences (view, document, ref_start, ref_end);
CREATE TABLE tolerated ({occurrence});
CREATE INDEX tolerated_pair ON tolerated (view, reference, hypothesis);
"""
_OCCURRENCE_TABLE = """
    view TEXT NOT NULL, pipeline TEXT NOT NULL, document TEXT NOT NULL,
    rank INTEGER NOT NULL, kind TEXT NOT NULL,
    substitutions INTEGER NOT NULL, deletions INTEGER NOT NULL,
    insertions INTEGER NOT NULL,
    ref_start INTEGER NOT NULL, ref_end INTEGER NOT NULL,
    hyp_start INTEGER NOT NULL, hyp_end INTEGER NOT NULL,
    reference TEXT NOT NULL, hypothesis TEXT NOT NULL,
    before TEXT NOT NULL, after TEXT NOT NULL,
    line INTEGER, rule TEXT, error_type TEXT NOT NULL,
    truth_word TEXT NOT NULL, read_word TEXT NOT NULL, attested INTEGER,
    word_distance REAL,
    PRIMARY KEY (view, pipeline, document, rank)
"""

#: Les regroupements offerts, et les colonnes qui font la clé de chacun.
GroupBy = Literal["confusion", "word", "kind", "type", "document", "pipeline"]
_GROUP_COLUMNS: dict[str, tuple[str, ...]] = {
    "confusion": ("reference", "hypothesis"),
    "word": ("truth_word", "read_word"),
    "kind": ("kind",),
    "type": ("error_type",),
    "document": ("document",),
    "pipeline": ("pipeline",),
}

#: Ordre des occurrences : celui du texte, les plus longues d'abord, ou les mots lus
#: les plus éloignés de celui de la VT d'abord.
OccurrenceOrder = Literal["text", "edits", "distance"]


class ErrorIndexStoreError(CinocError):
    """Index absent, illisible, ou d'un autre schéma."""


@dataclass(frozen=True)
class UnitRecord:
    """Une unité notée (vue × pipeline × document) et sa statistique publiée."""

    view: str
    pipeline: str
    document: str
    observation_id: str | None
    substitutions: int
    deletions: int
    insertions: int
    reference_length: int
    #: La ligne de chaque occurrence est-elle connue (``line_starts``) ?
    lines_located: bool
    #: Ces lignes sont-elles celles de la VT en mise en page, donc dessinables
    #: sur l'image (table ``lines``) ?
    lines_on_image: bool = False


@dataclass(frozen=True)
class TextRecord:
    """Les deux textes que la vue compare pour une unité (après son profil) :
    ceux dont les positions des occurrences sont les rangs."""

    view: str
    pipeline: str
    document: str
    reference: str
    hypothesis: str
    #: JSON : ``[ligne de VT, début, fin]`` de chaque ligne dans ``reference``,
    #: dans l'ordre du texte ; ``[]`` quand les lignes ne sont pas localisées.
    spans: str = "[]"


@dataclass(frozen=True)
class PageRecord:
    """Les dimensions de la page de VT d'un document (unités de sa géométrie)."""

    document: str
    width: int
    height: int


@dataclass(frozen=True)
class LineRecord:
    """La boîte d'une ligne de VT (à partir de 1, dans l'ordre du texte)."""

    document: str
    line: int
    x0: int
    y0: int
    x1: int
    y1: int


@dataclass(frozen=True)
class OccurrenceRecord:
    """Une occurrence, à sa place dans son unité."""

    view: str
    pipeline: str
    document: str
    rank: int
    kind: str
    substitutions: int
    deletions: int
    insertions: int
    ref_start: int
    ref_end: int
    hyp_start: int
    hyp_end: int
    reference: str
    hypothesis: str
    before: str
    after: str
    #: Ligne de la référence (à partir de 1), ``None`` si non localisée.
    line: int | None
    #: Pour une différence **tolérée** : ce qui la replie (le profil de la
    #: vue) ; ``None`` pour une occurrence comptée.
    rule: str | None
    #: Le type d'erreur (``app.error_types``) ; ``other`` si aucune règle.
    error_type: str = "other"
    #: Les mots entiers (de blanc à blanc) où tombe l'occurrence, dans la VT et
    #: dans la sortie : « règlements », « règlemens ».
    truth_word: str = ""
    read_word: str = ""
    #: Le mot lu existe-t-il dans la VT du run ? ``None`` : il n'a aucune lettre.
    attested: bool | None = None
    #: Les lettres que la forme n'explique pas entre ces deux mots
    #: (``evaluation.word_shape``) ; ``None`` : ce ne sont pas deux mots seuls.
    word_distance: float | None = None


#: Les deux tables d'occurrences : comptées (elles fondent la statistique) et
#: tolérées (repliées par le profil, jamais comptées — G4).
Table = Literal["occurrences", "tolerated"]
#: Une occurrence jugée au carnet : vue, pipeline, document, rang.
JudgedPlace = tuple[str, str, str, int]


@dataclass(frozen=True)
class OccurrenceFilter:
    """Une sélection d'occurrences ; un champ vide ne filtre pas."""

    view: str | None = None
    pipelines: tuple[str, ...] = ()
    documents: tuple[str, ...] = ()
    kinds: tuple[str, ...] = ()
    error_types: tuple[str, ...] = ()
    reference: str | None = None
    hypothesis: str | None = None
    truth_word: str | None = None
    read_word: str | None = None
    #: Sous-chaîne cherchée dans le texte de la référence **ou** de la sortie.
    contains: str | None = None
    #: Au moins une de ces chaînes lit le **même** texte au même endroit…
    same_as: tuple[str, ...] = ()
    #: … ou aucune d'elles.
    unlike: tuple[str, ...] = ()
    #: Au moins une de ces chaînes lit la VT à cet endroit.
    confirmed_by: tuple[str, ...] = ()
    attested: bool | None = None
    #: Parmi les occurrences jugées nommées ici, ou hors d'elles.
    among: tuple[JudgedPlace, ...] | None = None
    outside: tuple[JudgedPlace, ...] = ()


@dataclass(frozen=True)
class TallyRecord:
    """Les éditions d'un type dans une unité, séparées selon qu'une autre chaîne
    les lit aussi et qu'une personne les a jugées."""

    pipeline: str
    document: str
    error_type: str
    shared: bool
    judged: bool
    occurrences: int
    edits: int


@dataclass(frozen=True)
class GroupRecord:
    """Un groupe : sa clé, son nombre d'occurrences et d'éditions."""

    key: tuple[str, ...]
    occurrences: int
    edits: int


_OCCURRENCE_COLUMNS = tuple(f.name for f in fields(OccurrenceRecord))
_UNIT_COLUMNS = tuple(f.name for f in fields(UnitRecord))
_EDITS = "(substitutions + deletions + insertions)"


def _same_reading(table: str, peer: str) -> str:
    """``peer`` est l'occurrence ``o`` telle qu'une chaîne la lit : le même texte, au
    même endroit de la même VT."""
    return (
        f"FROM {table} AS {peer} WHERE {peer}.view = o.view "
        f"AND {peer}.document = o.document AND {peer}.ref_start = o.ref_start "
        f"AND {peer}.ref_end = o.ref_end AND {peer}.hypothesis = o.hypothesis"
    )


#: ``o`` est-elle jugée ? Un avis porte sur la VT et le texte lu : il vaut donc pour
#: toute chaîne qui lit la même chose au même endroit. Un paramètre : les places, en
#: JSON.
_JUDGED = (
    f"EXISTS (SELECT 1 {_same_reading('occurrences', 'j')} "
    "AND (j.view, j.pipeline, j.document, j.rank) IN (SELECT "
    + ", ".join(f"json_extract(value, '$[{i}]')" for i in range(4))
    + " FROM json_each(?)))"
)


class ErrorIndexStore:
    """Un fichier d'index : l'écrire d'un bloc, le lire par filtres typés."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def write(
        self,
        meta: Mapping[str, str],
        units: Iterable[UnitRecord],
        occurrences: Iterable[OccurrenceRecord],
        tolerated: Iterable[OccurrenceRecord] = (),
        *,
        texts: Iterable[TextRecord] = (),
        pages: Iterable[PageRecord] = (),
        lines: Iterable[LineRecord] = (),
        zones: Iterable[ZoneRecord] = (),
        line_events: Iterable[LineEventRecord] = (),
    ) -> None:
        """Écrit l'index entier dans un fichier voisin, puis le met en place."""
        partial = self.path.with_name(self.path.name + ".partiel")
        partial.unlink(missing_ok=True)
        with closing(sqlite3.connect(partial)) as connection:
            connection.executescript(_SCHEMA.format(occurrence=_OCCURRENCE_TABLE))
            connection.executescript(STRUCTURE_SCHEMA)
            connection.executemany(
                "INSERT INTO meta VALUES (?, ?)", sorted(meta.items())
            )
            connection.executemany(
                f"INSERT INTO units VALUES ({_marks(_UNIT_COLUMNS)})",
                (astuple(u) for u in units),
            )
            for table, records in (
                ("occurrences", occurrences),
                ("tolerated", tolerated),
            ):
                connection.executemany(
                    f"INSERT INTO {table} VALUES ({_marks(_OCCURRENCE_COLUMNS)})",
                    (astuple(o) for o in records),
                )
            for name, rows, width in (
                ("texts", texts, 6),
                ("pages", pages, 3),
                ("lines", lines, 6),
            ):
                connection.executemany(
                    f"INSERT INTO {name} VALUES ({', '.join('?' * width)})",
                    (astuple(r) for r in rows),
                )
            write_structure(connection, zones, line_events)
            connection.commit()
        os.replace(partial, self.path)

    def meta(self) -> dict[str, str]:
        with closing(self.connect()) as connection:
            return dict(connection.execute("SELECT key, value FROM meta").fetchall())

    def units(self) -> tuple[UnitRecord, ...]:
        """Toutes les unités, dans l'ordre (vue, pipeline, document)."""
        with closing(self.connect()) as connection:
            rows = connection.execute(
                f"SELECT {', '.join(_UNIT_COLUMNS)} FROM units "
                "ORDER BY view, pipeline, document"
            ).fetchall()
        return tuple(
            replace(
                UnitRecord(*row),
                lines_located=bool(row[-2]),
                lines_on_image=bool(row[-1]),
            )
            for row in rows
        )

    def text(self, view: str, pipeline: str, document: str) -> TextRecord | None:
        """Les textes comparés d'une unité, ``None`` si elle n'est pas indexée."""
        with closing(self.connect()) as connection:
            row = connection.execute(
                "SELECT * FROM texts WHERE view = ? AND pipeline = ? AND document = ?",
                (view, pipeline, document),
            ).fetchone()
        return None if row is None else TextRecord(*row)

    def page(self, document: str) -> tuple[PageRecord, tuple[LineRecord, ...]] | None:
        """La page de VT d'un document et ses lignes, ``None`` sans géométrie."""
        with closing(self.connect()) as connection:
            row = connection.execute(
                "SELECT * FROM pages WHERE document = ?", (document,)
            ).fetchone()
            lines = connection.execute(
                "SELECT * FROM lines WHERE document = ? ORDER BY line", (document,)
            ).fetchall()
        if row is None:
            return None
        return PageRecord(*row), tuple(LineRecord(*line) for line in lines)

    def search(
        self,
        selection: OccurrenceFilter,
        *,
        order: OccurrenceOrder = "text",
        limit: int,
        offset: int = 0,
        table: Table = "occurrences",
    ) -> tuple[int, tuple[OccurrenceRecord, ...]]:
        """``(total, page)`` des occurrences sélectionnées."""
        where, params = _where(selection, table)
        first = {"text": "", "edits": f"{_EDITS} DESC, "}
        first["distance"] = "word_distance DESC, "
        ordering = f"{first[order]}view, pipeline, document, rank"
        with closing(self.connect()) as connection:
            (total,) = connection.execute(
                f"SELECT COUNT(*) FROM {_table(table)} AS o {where}", params
            ).fetchone()
            rows = connection.execute(
                f"SELECT {', '.join(_OCCURRENCE_COLUMNS)} "
                f"FROM {_table(table)} AS o {where} "
                f"ORDER BY {ordering} LIMIT ? OFFSET ?",
                (*params, limit, offset),
            ).fetchall()
        return int(total), tuple(_occurrence(row) for row in rows)

    def count(
        self, selection: OccurrenceFilter, *, table: Table = "occurrences"
    ) -> int:
        """Le nombre d'occurrences sélectionnées."""
        where, params = _where(selection, table)
        with closing(self.connect()) as connection:
            (total,) = connection.execute(
                f"SELECT COUNT(*) FROM {_table(table)} AS o {where}", params
            ).fetchone()
        return int(total)

    def group(
        self,
        selection: OccurrenceFilter,
        by: GroupBy,
        *,
        order: OccurrenceOrder = "text",
        limit: int,
        offset: int = 0,
        table: Table = "occurrences",
    ) -> tuple[int, tuple[GroupRecord, ...]]:
        """``(nombre de groupes, page)`` : les groupes les plus fréquents d'abord
        (``order="edits"`` : les plus lourds en éditions ; ``"distance"`` : les
        mots les plus éloignés), puis par clé (ordre
        total, donc déterministe)."""
        count, edits = "COUNT(*)", f"SUM({_EDITS})"
        first, then = {
            "text": (count, edits),
            "edits": (edits, count),
            "distance": ("MAX(word_distance)", count),
        }[order]
        columns = ", ".join(_GROUP_COLUMNS[by])
        where, params = _where(selection, table)
        with closing(self.connect()) as connection:
            (total,) = connection.execute(
                f"SELECT COUNT(*) FROM (SELECT 1 FROM {_table(table)} AS o {where} "
                f"GROUP BY {columns})",
                params,
            ).fetchone()
            rows = connection.execute(
                f"SELECT {columns}, COUNT(*), SUM({_EDITS}) FROM {_table(table)} AS o "
                f"{where} GROUP BY {columns} "
                f"ORDER BY {first} DESC, {then} DESC, {columns} "
                "LIMIT ? OFFSET ?",
                (*params, limit, offset),
            ).fetchall()
        width = len(_GROUP_COLUMNS[by])
        return int(total), tuple(
            GroupRecord(tuple(row[:width]), int(row[width]), int(row[width + 1]))
            for row in rows
        )

    def tally(
        self,
        view: str,
        *,
        same_as: tuple[str, ...] = (),
        judged: tuple[JudgedPlace, ...] = (),
    ) -> tuple[TallyRecord, ...]:
        """Les éditions comptées de ``view``, par chaîne, document et type ; celles
        qu'une chaîne de ``same_as`` (une autre) lit aussi, et celles jugées sont
        comptées à part."""
        peers = _marks(same_as)
        alike = (
            f"EXISTS (SELECT 1 {_same_reading('occurrences', 'p')} "
            f"AND p.pipeline <> o.pipeline AND p.pipeline IN ({peers}))"
            if same_as
            else "0"
        )
        with closing(self.connect()) as connection:
            rows = connection.execute(
                f"SELECT o.pipeline, o.document, o.error_type, {alike} AS shared, "
                f"{_JUDGED} AS seen, COUNT(*), SUM({_EDITS}) "
                "FROM occurrences AS o WHERE o.view = ? "
                "GROUP BY o.pipeline, o.document, o.error_type, shared, seen "
                "ORDER BY o.pipeline, o.document, o.error_type, shared, seen",
                (*same_as, json.dumps(judged), view),
            ).fetchall()
        return tuple(
            TallyRecord(
                pipeline, document, error_type, bool(shared), bool(seen), count, edits
            )
            for pipeline, document, error_type, shared, seen, count, edits in rows
        )

    def connect(self) -> sqlite3.Connection:
        """Connexion en **lecture seule** (``mode=ro``) : rien de ce qui lit
        l'index ne peut l'écrire."""
        if not self.path.is_file():
            raise ErrorIndexStoreError(f"index introuvable : {self.path.name}")
        try:
            connection = sqlite3.connect(
                f"{self.path.resolve().as_uri()}?mode=ro", uri=True
            )
            connection.execute("SELECT key FROM meta LIMIT 1")
        except sqlite3.DatabaseError as exc:
            raise ErrorIndexStoreError(
                f"index illisible : {self.path.name} ({exc})"
            ) from exc
        return connection


def _table(table: Table) -> str:
    """Le nom de table, contrôlé : seules les deux tables d'occurrences."""
    if table not in ("occurrences", "tolerated"):
        raise ErrorIndexStoreError(f"table inconnue : {table!r}")
    return table


def _marks(columns: tuple[str, ...]) -> str:
    return ", ".join("?" for _ in columns)


def _occurrence(row: tuple[Any, ...]) -> OccurrenceRecord:
    record = OccurrenceRecord(*row)
    # SQLite n'a pas de booléen : 0 ou 1 en sort.
    seen = record.attested
    return replace(record, attested=None if seen is None else bool(seen))


def _where(
    selection: OccurrenceFilter, table: Table
) -> tuple[str, tuple[object, ...]]:
    """La clause ``WHERE`` d'un filtre, **paramétrée** : aucune valeur n'entre
    dans le texte de la requête."""
    clauses: list[str] = []
    params: list[object] = []
    for column, value in (
        ("view", selection.view),
        ("reference", selection.reference),
        ("hypothesis", selection.hypothesis),
        ("truth_word", selection.truth_word),
        ("read_word", selection.read_word),
    ):
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    for column, values in (
        ("pipeline", selection.pipelines),
        ("document", selection.documents),
        ("kind", selection.kinds),
        ("error_type", selection.error_types),
    ):
        if values:
            clauses.append(f"{column} IN ({_marks(values)})")
            params.extend(values)
    if selection.contains is not None:
        clauses.append("(instr(reference, ?) > 0 OR instr(hypothesis, ?) > 0)")
        params.extend((selection.contains, selection.contains))
    if selection.attested is not None:
        clauses.append("attested = ?")
        params.append(selection.attested)
    for chosen, negation in ((selection.same_as, ""), (selection.unlike, "NOT ")):
        if chosen:
            clauses.append(
                f"{negation}EXISTS (SELECT 1 {_same_reading(_table(table), 'p')} "
                f"AND p.pipeline <> o.pipeline AND p.pipeline IN ({_marks(chosen)}))"
            )
            params.extend(chosen)
    if selection.confirmed_by:
        # Une chaîne notée là, sans édition qui touche l'occurrence, y lit la VT.
        peers = _marks(selection.confirmed_by)
        clauses.append(
            "EXISTS (SELECT 1 FROM units AS u WHERE u.view = o.view "
            "AND u.document = o.document AND u.pipeline <> o.pipeline "
            f"AND u.pipeline IN ({peers}) AND NOT EXISTS (SELECT 1 "
            "FROM occurrences AS c WHERE c.view = u.view "
            "AND c.document = u.document AND c.pipeline = u.pipeline "
            "AND c.ref_start <= o.ref_end AND c.ref_end >= o.ref_start))"
        )
        params.extend(selection.confirmed_by)
    if selection.among is not None:
        clauses.append(_JUDGED)
        params.append(json.dumps(selection.among))
    if selection.outside:
        clauses.append(f"NOT {_JUDGED}")
        params.append(json.dumps(selection.outside))
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where, tuple(params)


__all__ = [
    "ErrorIndexStore",
    "ErrorIndexStoreError",
    "GroupBy",
    "GroupRecord",
    "JudgedPlace",
    "LineRecord",
    "OccurrenceFilter",
    "OccurrenceOrder",
    "OccurrenceRecord",
    "PageRecord",
    "Table",
    "TallyRecord",
    "TextRecord",
    "UnitRecord",
]
