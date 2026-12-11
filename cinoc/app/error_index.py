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
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import astuple, replace
from functools import partial
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cinoc.adapters.storage.error_index_store import (
    ErrorIndexStore,
    ErrorIndexStoreError,
    GroupBy,
    LineRecord,
    OccurrenceFilter,
    OccurrenceRecord,
    PageRecord,
    Table,
    TextRecord,
    UnitRecord,
)
from cinoc.app.error_types import OTHER, ErrorTypes, load_error_types
from cinoc.app.ground_truth_lines import ground_truth_lines
from cinoc.app.modules import ModuleRegistry
from cinoc.app.orchestrator import run
from cinoc.app.results import load_run_result
from cinoc.app.resume import ResumeStore
from cinoc.domain.errors import CinocError
from cinoc.domain.evaluation import EvaluationView
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.context import ScoredTexts
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.occurrences import (
    Occurrence,
    check_counts,
    line_starts,
    occurrences,
    tolerated,
)
from cinoc.evaluation.representations import prepare_text
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.statistics import EditCounts

#: La métrique dont l'index localise les éditions : le CER, au caractère.
INDEXED_METRIC = "cer"
#: Version du schéma de l'index ; un index d'une autre version est reconstruit.
INDEX_SCHEMA = "3"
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
    tolerated: int
    fingerprint: str


class OccurrenceQuery(BaseModel):
    """Une recherche d'occurrences ; tout est facultatif."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    view: str | None = None
    pipelines: tuple[str, ...] = ()
    documents: tuple[str, ...] = ()
    kinds: tuple[Literal["substitution", "deletion", "insertion", "mixed"], ...] = ()
    #: Types d'erreurs (``app.error_types``, ``other`` compris).
    error_types: tuple[str, ...] = ()
    reference: str | None = None
    hypothesis: str | None = None
    contains: str | None = None
    #: Les différences **tolérées** par le profil de la vue (G4) au lieu des
    #: occurrences comptées.
    tolerated: bool = False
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
    #: Ligne de la référence (à partir de 1), ``None`` si non localisée.
    line: int | None
    #: ``None`` : occurrence **comptée** ; sinon la règle qui la replie (G4).
    rule: str | None
    #: Le type d'erreur ; ``other`` : aucune règle ne la reconnaît.
    error_type: str


class TypeShare(BaseModel):
    """La part non classée (``other``) d'une sélection, quel que soit le type
    demandé : montrée partout où les types le sont (E5)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    unclassified: int
    occurrences: int


class OccurrencePage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    #: ``True`` : ces lignes sont des différences tolérées, hors de tout compte.
    tolerated: bool
    share: TypeShare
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
    tolerated: bool
    by: str
    share: TypeShare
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
    texts: dict[_Key, ScoredTexts] = {}

    def keep(scored: ScoredTexts) -> None:
        texts[(scored.view, scored.pipeline, scored.document)] = scored

    run(
        spec,
        registry=registry,
        code_version=code_version,
        resume_store=ResumeStore(resume_dir),
        mode="rescore",
        paths_root=paths_root,
        text_sink=keep,
    )
    views = {view.name: view for view in spec.evaluation.views}
    types = load_error_types()
    geometry = {
        document.id: lines
        for document in spec.corpus.documents
        if (lines := ground_truth_lines(document)) is not None
    }
    compared: list[TextRecord] = []
    units: list[UnitRecord] = []
    found: list[OccurrenceRecord] = []
    folded: list[OccurrenceRecord] = []
    for key, stat, observation_id in _published_counts(published):
        if key not in texts:
            raise ErrorIndexError(
                f"{_named(key)} : le run publie un CER que la re-notation n'a pas "
                "relu — le cache n'est pas celui de ce run."
            )
        scored, view = texts[key], views[key[0]]
        unit = occurrences(scored.reference, scored.hypothesis)
        try:
            check_counts(unit, stat)
        except EvaluationError as exc:
            raise ErrorIndexError(f"{_named(key)} : {exc}") from exc
        fold = partial(prepare_text, view=view)
        raw_reference = scored.raw_reference
        starts = None if raw_reference is None else line_starts(raw_reference, fold)
        page = geometry.get(key[2])
        # La ligne k du texte noté est la ligne k de l'ALTO seulement si la vue
        # a noté **ce** texte, avant son profil (zones exclues comprises).
        on_image = (
            starts is not None and page is not None and page.text == raw_reference
        )
        units.append(
            UnitRecord(
                *key, observation_id, *_counts(stat), starts is not None, on_image
            )
        )
        compared.append(TextRecord(*key, str(scored.reference), str(scored.hypothesis)))
        found += [
            _record(
                key,
                o,
                None if starts is None else bisect_right(starts, o.ref_start),
                None,
                types,
            )
            for o in unit
        ]
        if raw_reference is not None and scored.raw_hypothesis is not None:
            folded += [
                _record(
                    key,
                    o,
                    raw_reference.count("\n", 0, o.ref_start) + 1,
                    _rule(view),
                    types,
                )
                for o in tolerated(raw_reference, scored.raw_hypothesis, fold)
            ]
    drawn = {u.document for u in units if u.lines_on_image}
    pages = [
        PageRecord(d, geometry[d].width, geometry[d].height) for d in sorted(drawn)
    ]
    boxes = [
        LineRecord(d, k, *box)
        for d in sorted(drawn)
        for k, box in enumerate(geometry[d].boxes, start=1)
    ]
    fingerprint = _fingerprint(units, found, folded, (compared, pages, boxes))
    path = index_path_for(result_path)
    ErrorIndexStore(path).write(
        {
            "schema": INDEX_SCHEMA,
            "run_id": published.manifest.run_id,
            "metric": INDEXED_METRIC,
            "fingerprint": fingerprint,
            "views": json.dumps(sorted({u.view for u in units})),
            "pipelines": json.dumps(sorted({u.pipeline for u in units})),
            "occurrences": str(len(found)),
            "tolerated": str(len(folded)),
            "error_types": types.digest,
        },
        units,
        found,
        folded,
        texts=compared,
        pages=pages,
        lines=boxes,
    )
    return IndexSummary(
        run_id=published.manifest.run_id,
        path=path.name,
        units=len(units),
        occurrences=len(found),
        tolerated=len(folded),
        fingerprint=fingerprint,
    )


class IndexDescription(BaseModel):
    """Ce qu'un index contient : de quoi construire une recherche."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    metric: str
    views: tuple[str, ...]
    pipelines: tuple[str, ...]
    occurrences: int
    tolerated: int
    fingerprint: str


def describe_index(result_path: Path) -> IndexDescription:
    """Les vues, pipelines et totaux de l'index de ``result_path``."""
    _, meta = open_index(result_path, None, ())
    return IndexDescription(
        run_id=meta["run_id"],
        metric=meta["metric"],
        views=tuple(json.loads(meta["views"])),
        pipelines=tuple(json.loads(meta["pipelines"])),
        occurrences=int(meta["occurrences"]),
        tolerated=int(meta["tolerated"]),
        fingerprint=meta["fingerprint"],
    )


def search_occurrences(result_path: Path, query: OccurrenceQuery) -> OccurrencePage:
    """Les occurrences de l'index de ``result_path`` qui répondent à ``query``."""
    store, meta = open_index(result_path, query.view, query.pipelines)
    total, records = store.search(
        _selection(query),
        order=query.order,
        limit=query.limit,
        offset=query.offset,
        table="tolerated" if query.tolerated else "occurrences",
    )
    following = query.offset + len(records)
    return OccurrencePage(
        run_id=meta["run_id"],
        tolerated=query.tolerated,
        share=_share(store, query),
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
    store, meta = open_index(result_path, query.view, query.pipelines)
    total, groups = store.group(
        _selection(query),
        by,
        limit=query.limit,
        offset=query.offset,
        table="tolerated" if query.tolerated else "occurrences",
    )
    names = {"confusion": ("reference", "hypothesis"), "type": ("error_type",)}.get(
        by, (by,)
    )
    following = query.offset + len(groups)
    return GroupPage(
        run_id=meta["run_id"],
        view=query.view,
        metric=meta["metric"],
        tolerated=query.tolerated,
        by=by,
        share=_share(store, query),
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


def _fingerprint(
    units: list[UnitRecord],
    found: list[OccurrenceRecord],
    folded: list[OccurrenceRecord],
    rest: tuple[list[TextRecord], list[PageRecord], list[LineRecord]],
) -> str:
    """SHA-256 du contenu rangé, dans un ordre total : deux constructions des
    mêmes entrées ont la même empreinte (G3)."""
    digest = hashlib.sha256()
    texts, pages, lines = rest
    for name, rows in (
        ("texts", [astuple(r) for r in texts]),
        ("pages", [astuple(r) for r in pages]),
        ("lines", [astuple(r) for r in lines]),
    ):
        digest.update(name.encode())
        for row in sorted(rows):
            digest.update(json.dumps(row).encode())
    for record in sorted(units, key=lambda u: (u.view, u.pipeline, u.document)):
        digest.update(json.dumps(record.__dict__, sort_keys=True).encode())
    for table, records in (("occurrences", found), ("tolerated", folded)):
        digest.update(table.encode())
        for occurrence in sorted(
            records, key=lambda o: (o.view, o.pipeline, o.document, o.rank)
        ):
            digest.update(json.dumps(occurrence.__dict__, sort_keys=True).encode())
    return digest.hexdigest()


def _record(
    key: _Key,
    occurrence: Occurrence,
    line: int | None,
    rule: str | None,
    types: ErrorTypes,
) -> OccurrenceRecord:
    return OccurrenceRecord(
        *key,
        **occurrence.model_dump(exclude={"rank"}),
        rank=occurrence.rank,
        line=line,
        rule=rule,
        error_type=types.classify(occurrence),
    )


def _rule(view: EvaluationView) -> str:
    """Ce qui replie une différence tolérée : le profil de la vue, et les
    caractères qu'elle exclut."""
    parts = (
        [f"profil {view.normalization_profile}"] if view.normalization_profile else []
    )
    if view.char_exclude:
        parts.append(f"exclus {view.char_exclude!r}")
    return " + ".join(parts) or "aucune"


def open_index(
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


def _share(store: ErrorIndexStore, query: OccurrenceQuery) -> TypeShare:
    """Combien d'occurrences de la sélection, hors filtre de type, sont
    ``other`` — et sur combien."""
    selection = replace(_selection(query), error_types=())
    table: Table = "tolerated" if query.tolerated else "occurrences"
    return TypeShare(
        unclassified=store.count(replace(selection, error_types=(OTHER,)), table=table),
        occurrences=store.count(selection, table=table),
    )


def _selection(query: OccurrenceQuery) -> OccurrenceFilter:
    return OccurrenceFilter(
        view=query.view,
        pipelines=query.pipelines,
        documents=query.documents,
        kinds=query.kinds,
        error_types=query.error_types,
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
    "IndexDescription",
    "IndexSummary",
    "OccurrencePage",
    "OccurrenceQuery",
    "OccurrenceRow",
    "TypeShare",
    "build_error_index",
    "describe_index",
    "group_occurrences",
    "index_path_for",
    "open_index",
    "search_occurrences",
]
