"""L'index des erreurs d'un run (couche 6) : le construire, le chercher.

Un ``RunResult`` dit **combien** d'éditions chaque moteur fait sur chaque page ;
l'index dit **lesquelles et où**, sans plafond, pour qu'une personne ou un agent
cherche « tous les ſ lus f » ou « les pages où ce moteur saute des lignes ».

**L'index ne contredit jamais le banc** (G2, D-406). Il se construit en
**re-notant** le run depuis son cache, sans appeler aucun moteur
(``mode="rescore"``) : les textes viennent de la notation elle-même
(``text_sink``), tels que la métrique les a comparés. Les occurrences de chaque
unité sont tirées du chemin canonique de sa statistique ; leurs comptes doivent
retomber **exactement** sur les (S, D, I) du CER que publie le ``RunResult``
servi — sinon la construction est refusée, et l'index n'existe pas.

**Déterministe** (G3) : l'index porte une empreinte de son contenu, la même à
chaque construction des mêmes entrées.

Ce module ne mesure rien de neuf et n'invente aucune lecture : il range les
éditions d'une statistique publiée, et les rend filtrées, triées ou groupées.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cinoc.adapters.storage.error_index_store import (
    ErrorIndexStore,
    ErrorIndexStoreError,
    GroupBy,
    OccurrenceFilter,
    OccurrenceRecord,
    UnitRecord,
)
from cinoc.app.modules import ModuleRegistry
from cinoc.app.orchestrator import run
from cinoc.app.results import load_run_result
from cinoc.app.resume import ResumeStore
from cinoc.domain.errors import CinocError
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.occurrences import check_counts, occurrences
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.statistics import EditCounts

#: La métrique dont l'index localise les éditions : le CER, au caractère.
INDEXED_METRIC = "cer"
#: Version du schéma de l'index ; un index d'une autre version est reconstruit.
INDEX_SCHEMA = "1"
#: Lignes rendues au plus par page de recherche.
MAX_LIMIT = 500

_Key = tuple[str, str, str]


class ErrorIndexError(CinocError):
    """Index introuvable, d'un autre run, ou contraire au banc."""


class IndexSummary(BaseModel):
    """Ce qu'une construction a rangé."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    path: str
    units: int
    occurrences: int
    fingerprint: str


class OccurrenceQuery(BaseModel):
    """Une recherche d'occurrences ; tout est facultatif."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    view: str | None = None
    pipelines: tuple[str, ...] = ()
    documents: tuple[str, ...] = ()
    kinds: tuple[Literal["substitution", "deletion", "insertion", "mixed"], ...] = ()
    reference: str | None = None
    hypothesis: str | None = None
    contains: str | None = None
    order: Literal["text", "edits"] = "text"
    limit: int = Field(default=50, ge=1, le=MAX_LIMIT)
    offset: int = Field(default=0, ge=0)


class OccurrenceRow(BaseModel):
    """Une occurrence et sa provenance (run, vue, métrique, pipeline, page)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    view: str
    metric: str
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


class OccurrencePage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    total: int
    rows: tuple[OccurrenceRow, ...]
    next_offset: int | None


class GroupRow(BaseModel):
    """Un groupe d'occurrences : sa clé, combien, et combien d'éditions."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: dict[str, str]
    occurrences: int
    edits: int


class GroupPage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    view: str | None
    metric: str
    by: str
    total_groups: int
    rows: tuple[GroupRow, ...]
    next_offset: int | None


def index_path_for(result_path: Path) -> Path:
    """L'index d'un ``RunResult`` : à côté de lui, ``<nom>.errors.sqlite``."""
    return result_path.with_name(f"{result_path.stem}.errors.sqlite")


def build_error_index(
    result_path: Path,
    spec: RunSpec,
    *,
    resume_dir: Path,
    registry: ModuleRegistry,
    code_version: str,
    paths_root: Path | None = None,
) -> IndexSummary:
    """Re-note le run depuis ``resume_dir`` (aucun moteur), range les
    occurrences de chaque unité notée au CER, vérifie qu'elles retombent sur
    le ``RunResult`` de ``result_path``, et écrit l'index à côté de lui."""
    published = load_run_result(result_path)
    texts: dict[_Key, tuple[str, str]] = {}

    def keep(view: str, pipeline: str, document: str, ref: str, hyp: str) -> None:
        texts[(view, pipeline, document)] = (ref, hyp)

    run(
        spec,
        registry=registry,
        code_version=code_version,
        resume_store=ResumeStore(resume_dir),
        mode="rescore",
        paths_root=paths_root,
        text_sink=keep,
    )
    units: list[UnitRecord] = []
    found: list[OccurrenceRecord] = []
    for key, stat, observation_id in _published_counts(published):
        if key not in texts:
            raise ErrorIndexError(
                f"{_named(key)} : le run publie un CER que la re-notation n'a pas "
                "relu — le cache n'est pas celui de ce run."
            )
        unit = occurrences(*texts[key])
        try:
            check_counts(unit, stat)
        except EvaluationError as exc:
            raise ErrorIndexError(f"{_named(key)} : {exc}") from exc
        units.append(UnitRecord(*key, observation_id, *_counts(stat)))
        found += [
            OccurrenceRecord(*key, **o.model_dump(exclude={"rank"}), rank=o.rank)
            for o in unit
        ]
    fingerprint = _fingerprint(units, found)
    path = index_path_for(result_path)
    ErrorIndexStore(path).write(
        {
            "schema": INDEX_SCHEMA,
            "run_id": published.manifest.run_id,
            "metric": INDEXED_METRIC,
            "fingerprint": fingerprint,
            "views": json.dumps(sorted({u.view for u in units})),
            "pipelines": json.dumps(sorted({u.pipeline for u in units})),
        },
        units,
        found,
    )
    return IndexSummary(
        run_id=published.manifest.run_id,
        path=path.name,
        units=len(units),
        occurrences=len(found),
        fingerprint=fingerprint,
    )


def search_occurrences(result_path: Path, query: OccurrenceQuery) -> OccurrencePage:
    """Les occurrences de l'index de ``result_path`` qui répondent à ``query``."""
    store, meta = _opened(result_path, query.view, query.pipelines)
    total, records = store.search(
        _selection(query), order=query.order, limit=query.limit, offset=query.offset
    )
    following = query.offset + len(records)
    return OccurrencePage(
        run_id=meta["run_id"],
        total=total,
        rows=tuple(
            OccurrenceRow(metric=meta["metric"], **record.__dict__)
            for record in records
        ),
        next_offset=following if following < total else None,
    )


def group_occurrences(
    result_path: Path, query: OccurrenceQuery, by: GroupBy
) -> GroupPage:
    """Les occurrences sélectionnées, groupées par ``by`` (confusion
    référence → sortie, type, page ou pipeline), les plus fréquentes d'abord."""
    store, meta = _opened(result_path, query.view, query.pipelines)
    total, groups = store.group(
        _selection(query), by, limit=query.limit, offset=query.offset
    )
    names = {"confusion": ("reference", "hypothesis")}.get(by, (by,))
    following = query.offset + len(groups)
    return GroupPage(
        run_id=meta["run_id"],
        view=query.view,
        metric=meta["metric"],
        by=by,
        total_groups=total,
        rows=tuple(
            GroupRow(
                key=dict(zip(names, g.key, strict=True)),
                occurrences=g.occurrences,
                edits=g.edits,
            )
            for g in groups
        ),
        next_offset=following if following < total else None,
    )


def _published_counts(
    result: RunResult,
) -> Iterator[tuple[_Key, EditCounts, str | None]]:
    """Les unités dont le ``RunResult`` publie une statistique CER **notée**."""
    for document in result.documents:
        for score in document.scores:
            if (
                score.metric == INDEXED_METRIC
                and isinstance(score.stat, EditCounts)
                and score.applicability == "applicable"
            ):
                yield (
                    (document.view, document.pipeline, document.document_id),
                    score.stat,
                    None if score.observation_id is None else str(score.observation_id),
                )


def _counts(stat: EditCounts) -> tuple[int, int, int, int]:
    return stat.substitutions, stat.deletions, stat.insertions, stat.reference_length


def _named(key: _Key) -> str:
    view, pipeline, document = key
    return f"vue {view!r}, pipeline {pipeline!r}, document {document!r}"


def _fingerprint(units: list[UnitRecord], found: list[OccurrenceRecord]) -> str:
    """SHA-256 du contenu rangé, dans un ordre total : deux constructions des
    mêmes entrées ont la même empreinte (G3)."""
    digest = hashlib.sha256()
    for record in sorted(units, key=lambda u: (u.view, u.pipeline, u.document)):
        digest.update(json.dumps(record.__dict__, sort_keys=True).encode())
    for occurrence in sorted(
        found, key=lambda o: (o.view, o.pipeline, o.document, o.rank)
    ):
        digest.update(json.dumps(occurrence.__dict__, sort_keys=True).encode())
    return digest.hexdigest()


def _opened(
    result_path: Path, view: str | None, pipelines: tuple[str, ...]
) -> tuple[ErrorIndexStore, dict[str, str]]:
    """L'index du run, vérifié : présent, de ce schéma, et les noms demandés
    connus (refusés en les nommant, jamais servis comme une liste vide)."""
    store = ErrorIndexStore(index_path_for(result_path))
    try:
        meta = store.meta()
    except ErrorIndexStoreError as exc:
        raise ErrorIndexError(
            f"{exc} — construisez-le : cinoc errors build {result_path.name} "
            "--spec … --resume-dir …"
        ) from exc
    if meta.get("schema") != INDEX_SCHEMA:
        raise ErrorIndexError("index d'un autre schéma : reconstruisez-le.")
    views, known = json.loads(meta["views"]), json.loads(meta["pipelines"])
    if view is not None and view not in views:
        raise ErrorIndexError(f"vue {view!r} absente de l'index (connues : {views}).")
    unknown = [p for p in pipelines if p not in known]
    if unknown:
        raise ErrorIndexError(f"pipeline(s) {unknown} absent(s) (connus : {known}).")
    return store, meta


def _selection(query: OccurrenceQuery) -> OccurrenceFilter:
    return OccurrenceFilter(
        view=query.view,
        pipelines=query.pipelines,
        documents=query.documents,
        kinds=query.kinds,
        reference=query.reference,
        hypothesis=query.hypothesis,
        contains=query.contains,
    )


__all__ = [
    "INDEXED_METRIC",
    "MAX_LIMIT",
    "ErrorIndexError",
    "GroupPage",
    "GroupRow",
    "IndexSummary",
    "OccurrencePage",
    "OccurrenceQuery",
    "OccurrenceRow",
    "build_error_index",
    "group_occurrences",
    "index_path_for",
    "search_occurrences",
]
