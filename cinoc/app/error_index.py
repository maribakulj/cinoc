"""L'index des erreurs d'un run (couche 6) : le construire, le chercher.

Un ``RunResult`` dit **combien** d'éditions chaque moteur fait sur chaque page ;
l'index dit **lesquelles et où**, sans plafond, pour qu'une personne ou un agent
cherche « tous les ſ lus f » ou « les pages où ce moteur saute des lignes ».

**L'index ne contredit jamais le banc** (G2, D-406). Il se construit en
**re-notant** le run depuis son cache, sans appeler aucun moteur
(``mode="rescore"``) : les textes viennent de la notation elle-même
(``scored_sink``), tels que la métrique les a comparés. Les occurrences de chaque
unité sont tirées du chemin canonique de sa statistique ; leurs comptes doivent
retomber **exactement** sur la statistique que publie le ``RunResult`` servi —
sinon la construction est refusée, et l'index n'existe pas. La re-notation doit
aussi porter sur les mêmes octets (vérité terrain, sortie) et les mêmes choix de
protocole, quelle que soit la version de Cinoc qui a noté : une VT corrigée depuis
peut donner les mêmes comptes sur un autre texte. L'index porte l'empreinte du
résultat qu'il décrit, et n'est plus lu si le fichier en est un autre (D-418).

**Une métrique par vue** (D-416), nommée partout où l'index est lu : le CER quand
la vue le publie ; sinon — une campagne de contrôle de segmentation ne note que la
mise en page — celle de sa règle de tri, ou le CER par groupe de régions, ou le CER
par région. Un run où rien de cela n'est noté est refusé, jamais rangé vide.

**Déterministe** (G3) : l'index porte une empreinte de son contenu, la même à
chaque construction des mêmes entrées.

Ce module ne mesure rien de neuf et n'invente aucune lecture : il range les
éditions d'une statistique publiée, et les rend filtrées, triées ou groupées.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cinoc.adapters.storage.error_index_store import (
    ErrorIndexStore,
    ErrorIndexStoreError,
    GroupBy,
    LineRecord,
    OccurrenceFilter,
    PageRecord,
    Table,
)
from cinoc.app import _indexed_unit as region_units
from cinoc.app._index_fingerprint import index_fingerprint
from cinoc.app._index_identity import (
    IndexIdentityError,
    published_repetition,
    same_observations,
)
from cinoc.app._indexed_unit import IndexedUnit, UnitKey, region_unit, text_unit
from cinoc.app.error_types import OTHER, load_error_types
from cinoc.app.ground_truth_lines import ground_truth_lines
from cinoc.app.modules import ModuleRegistry
from cinoc.app.orchestrator import run
from cinoc.app.results import load_run_result, result_digest
from cinoc.app.resume import ResumeStore
from cinoc.app.structure_index import (
    StructureCollector,
    StructureMismatchError,
    structure_views,
)
from cinoc.domain.errors import CinocError
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.context import ScoredLayouts, ScoredTexts
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.statistics import EditCounts, ErrorCounts

#: La métrique dont l'index localise les éditions quand la vue la publie.
INDEXED_METRIC = "cer"
#: À défaut, les CER par région de la VT, dans l'ordre où ils sont retenus →
#: compare-t-elle des groupes de régions ? Le groupe d'abord : il ne compte pas
#: comme erreurs la taille des blocs d'un moteur (D-338).
REGION_METRICS = {"reference_group_cer": True, "reference_region_cer": False}
#: Version du schéma de l'index ; un index d'une autre version est reconstruit.
INDEX_SCHEMA = "7"
#: Lignes rendues au plus par page de recherche.
MAX_LIMIT = 500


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
    #: Zones et événements de lignes rangés (D-427).
    zones: int = 0
    line_events: int = 0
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
    #: Les métriques des vues groupées ensemble (plusieurs si ``view`` est absente
    #: et que les vues n'ont pas la même).
    metrics: tuple[str, ...]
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
    occurrences de chaque unité notée à la métrique de sa vue, vérifie qu'elles
    retombent sur le ``RunResult`` de ``result_path``, et écrit l'index à côté de
    lui."""
    digest = result_digest(result_path)
    published = load_run_result(result_path)
    metrics = indexed_metrics(spec)
    if not metrics and not structure_views(spec):
        raise ErrorIndexError(
            f"aucune vue de ce run ne note {INDEXED_METRIC}, "
            f"{' ni '.join(REGION_METRICS)}, ni la structure : rien à ranger."
        )
    collector = StructureCollector(spec)
    texts: dict[UnitKey, ScoredTexts] = {}
    regions: dict[UnitKey, region_units.RegionPairs] = {}

    def keep(scored: ScoredTexts | ScoredLayouts) -> None:
        key = (scored.view, scored.pipeline, scored.document)
        metric = metrics.get(scored.view)
        if isinstance(scored, ScoredTexts):
            if metric == INDEXED_METRIC:
                texts[key] = scored
        else:
            collector.keep(scored)
            if metric in REGION_METRICS:
                # Les paires seules sont gardées, pas les mises en page.
                grouped = REGION_METRICS[metric]
                regions[key] = region_units.region_pairs_of(
                    scored.context, grouped=grouped
                )

    try:
        rescored = run(
            spec,
            registry=registry,
            code_version=code_version,
            resume_store=ResumeStore(resume_dir),
            mode="rescore",
            repetition_id=published_repetition(published),
            paths_root=paths_root,
            artifact_sink=same_observations(published, spec),
            scored_sink=keep,
        )
        structure = collector.checked(published)
    except (IndexIdentityError, StructureMismatchError) as exc:
        raise ErrorIndexError(str(exc)) from exc
    again = {key: stat for key, stat, _ in _published_counts(rescored, metrics)}
    views = {view.name: view for view in spec.evaluation.views}
    types = load_error_types()
    geometry = {
        document.id: lines
        for document in spec.corpus.documents
        if (lines := ground_truth_lines(document)) is not None
    }
    indexed: list[IndexedUnit] = []
    for key, stat, observation_id in _published_counts(published, metrics):
        if again.get(key) != stat:
            raise ErrorIndexError(
                f"{_named(key)} : la re-notation ne retrouve pas les comptes du run "
                "(mesure changée depuis) — l'index contredirait le banc. Re-notez le "
                "run, puis indexez le nouveau résultat."
            )
        page = geometry.get(key[2])
        try:
            if isinstance(stat, EditCounts) and key in texts:
                unit = text_unit(
                    key, observation_id, stat, texts[key],
                    view=views[key[0]], types=types, page=page,
                )  # fmt: skip
            elif isinstance(stat, ErrorCounts) and key in regions:
                unit = region_unit(
                    key, observation_id, stat, regions[key],
                    view=views[key[0]], types=types, page=page,
                )  # fmt: skip
            else:
                raise ErrorIndexError(
                    f"{_named(key)} : le run publie {metrics[key[0]]}, que la "
                    "re-notation n'a pas relu — le cache n'est pas celui de ce run."
                )
        except EvaluationError as exc:
            raise ErrorIndexError(f"{_named(key)} : {exc}") from exc
        indexed.append(unit)
    if not indexed and not any(structure):
        raise ErrorIndexError(
            "aucune unité notée ("
            + ", ".join(f"vue {v!r} : {m}" for v, m in sorted(metrics.items()))
            + ") : rien à ranger."
        )
    units = [i.unit for i in indexed]
    compared = [i.text for i in indexed]
    found = [o for i in indexed for o in i.found]
    folded = [o for i in indexed for o in i.folded]
    drawn = {u.document for u in units if u.lines_on_image}
    pages = [
        PageRecord(d, geometry[d].width, geometry[d].height) for d in sorted(drawn)
    ]
    boxes = [
        LineRecord(d, k, *box)
        for d in sorted(drawn)
        for k, box in enumerate(geometry[d].boxes, start=1)
    ]
    metrics = {v: metrics[v] for v in sorted({u.view for u in units})}
    fingerprint = index_fingerprint(
        metrics, units, found, folded, (compared, pages, boxes), structure
    )
    zones, events = structure
    rows = [(z.view, z.pipeline) for z in zones] + [
        (e.view, e.pipeline) for e in events
    ]
    shaped = sorted({view for view, _ in rows})
    path = index_path_for(result_path)
    ErrorIndexStore(path).write(
        {
            "schema": INDEX_SCHEMA,
            "run_id": published.manifest.run_id,
            "result": digest,
            "metrics": json.dumps(metrics),
            "fingerprint": fingerprint,
            "views": json.dumps(list(metrics)),
            "structure_views": json.dumps(shaped),
            "pipelines": json.dumps(
                sorted({u.pipeline for u in units} | {pipeline for _, pipeline in rows})
            ),
            "occurrences": str(len(found)),
            "tolerated": str(len(folded)),
            "zones": str(len(zones)),
            "line_events": str(len(events)),
            "error_types": types.digest,
        },
        units,
        found,
        folded,
        texts=compared,
        pages=pages,
        lines=boxes,
        zones=zones,
        line_events=events,
    )
    return IndexSummary(
        run_id=published.manifest.run_id,
        path=path.name,
        units=len(units),
        occurrences=len(found),
        tolerated=len(folded),
        zones=len(zones),
        line_events=len(events),
        fingerprint=fingerprint,
    )


class IndexDescription(BaseModel):
    """Ce qu'un index contient : de quoi construire une recherche."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    #: Vue → la métrique dont ses occurrences sont les éditions.
    metrics: dict[str, str]
    views: tuple[str, ...]
    pipelines: tuple[str, ...]
    occurrences: int
    tolerated: int
    #: Les vues dont la structure est rangée, et ce qu'elles rangent (D-427).
    structure_views: tuple[str, ...] = ()
    zones: int = 0
    line_events: int = 0
    fingerprint: str


def describe_index(result_path: Path) -> IndexDescription:
    """Les vues, pipelines et totaux de l'index de ``result_path``."""
    _, meta = open_index(result_path, None, ())
    return IndexDescription(
        run_id=meta["run_id"],
        metrics=json.loads(meta["metrics"]),
        views=tuple(json.loads(meta["views"])),
        pipelines=tuple(json.loads(meta["pipelines"])),
        occurrences=int(meta["occurrences"]),
        tolerated=int(meta["tolerated"]),
        structure_views=tuple(json.loads(meta["structure_views"])),
        zones=int(meta["zones"]),
        line_events=int(meta["line_events"]),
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
    metrics: dict[str, str] = json.loads(meta["metrics"])
    return OccurrencePage(
        run_id=meta["run_id"],
        tolerated=query.tolerated,
        share=_share(store, query),
        total=total,
        rows=tuple(
            OccurrenceRow(metric=metrics[record.view], **record.__dict__)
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
    metrics: dict[str, str] = json.loads(meta["metrics"])
    return GroupPage(
        run_id=meta["run_id"],
        view=query.view,
        metrics=tuple(
            sorted(
                {m for v, m in metrics.items() if query.view is None or v == query.view}
            )
        ),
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


def indexed_metrics(spec: RunSpec) -> dict[str, str]:
    """Vue → la métrique dont l'index range les éditions (voir le module) ; une vue
    qui n'en note aucune n'y est pas."""
    triage = spec.evaluation.triage
    chosen: dict[str, str] = {}
    for view in spec.evaluation.views:
        declared = (
            (triage.metric,)
            if triage is not None
            and triage.view == view.name
            and triage.metric in REGION_METRICS
            else ()
        )
        for metric in (INDEXED_METRIC, *declared, *REGION_METRICS):
            if metric in view.metric_names:
                chosen[view.name] = metric
                break
    return chosen


def _published_counts(
    result: RunResult, metrics: dict[str, str]
) -> Iterator[tuple[UnitKey, EditCounts | ErrorCounts, str | None]]:
    """Les unités dont le ``RunResult`` publie une statistique **notée** à la
    métrique indexée de leur vue."""
    for document in result.documents:
        for score in document.scores:
            if (
                score.metric == metrics.get(document.view)
                and isinstance(score.stat, EditCounts | ErrorCounts)
                and score.applicability == "applicable"
            ):
                yield (
                    (document.view, document.pipeline, document.document_id),
                    score.stat,
                    None if score.observation_id is None else str(score.observation_id),
                )


def _named(key: UnitKey) -> str:
    view, pipeline, document = key
    return f"vue {view!r}, pipeline {pipeline!r}, document {document!r}"


def open_index(
    result_path: Path, view: str | None, pipelines: tuple[str, ...]
) -> tuple[ErrorIndexStore, dict[str, str]]:
    """L'index du run, vérifié : présent, de ce schéma, construit sur **ce**
    résultat (D-418) avec ces types d'erreurs, et les noms demandés connus (refusés
    en les nommant, jamais servis comme une liste vide)."""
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
    if meta["result"] != result_digest(result_path):
        raise ErrorIndexError(
            f"l'index décrit un autre résultat (run {meta['run_id']!r}) que "
            f"{result_path.name} : reconstruisez-le."
        )
    if meta["error_types"] != load_error_types().digest:
        raise ErrorIndexError(
            "les types d'erreurs ont changé depuis l'index : reconstruisez-le."
        )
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
    "REGION_METRICS",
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
    "indexed_metrics",
    "open_index",
    "search_occurrences",
]
