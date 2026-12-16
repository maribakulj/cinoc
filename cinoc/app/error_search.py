"""Chercher, trier et grouper dans l'index des erreurs d'un run (couche 6).

L'index (``error_index``) range chaque édition d'une statistique publiée ; ce module
la rend filtrée, triée, groupée ou exportée. Il ne compte rien de neuf : une page de
recherche dit toujours le total, la métrique et la part non classée.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import replace
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cinoc.adapters.storage.error_index_store import (
    ErrorIndexStore,
    GroupBy,
    OccurrenceFilter,
    OccurrenceOrder,
    Table,
)
from cinoc.app.error_index import ErrorIndexError, open_index
from cinoc.app.error_types import NATURES, OTHER, Nature, load_error_types
from cinoc.app.notebook import STATUSES, Status, judged_occurrences

#: Lignes rendues au plus par page de recherche.
MAX_LIMIT = 500
#: Aucun type ne porte ce nom : une sélection vide reste vide.
NO_TYPE = ""


class OccurrenceQuery(BaseModel):
    """Une recherche d'occurrences ; tout est facultatif."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    view: str | None = None
    pipelines: tuple[str, ...] = ()
    documents: tuple[str, ...] = ()
    kinds: tuple[Literal["substitution", "deletion", "insertion", "mixed"], ...] = ()
    #: Types d'erreurs (``app.error_types``, ``other`` compris).
    error_types: tuple[str, ...] = ()
    #: Natures des types : ``convention``, ``truth``, ``error`` (``other`` compris).
    natures: tuple[Nature, ...] = ()
    reference: str | None = None
    hypothesis: str | None = None
    #: Le mot entier de la VT, ou le mot lu, exactement.
    truth_word: str | None = None
    read_word: str | None = None
    contains: str | None = None
    #: Les différences **tolérées** par le profil de la vue (G4) au lieu des
    #: occurrences comptées.
    tolerated: bool = False
    #: Au moins une de ces chaînes lit la même chose au même endroit : contre la VT,
    #: deux lectures indépendantes la rendent suspecte. ``unlike`` : aucune d'elles.
    same_as: tuple[str, ...] = ()
    unlike: tuple[str, ...] = ()
    #: Au moins une de ces chaînes lit la VT à cet endroit : elle la confirme.
    confirmed_by: tuple[str, ...] = ()
    #: Le mot lu existe (ou non) dans la VT du run : un mot faux mais plausible, ou
    #: une suite de lettres qui se repère à l'œil.
    attested: bool | None = None
    #: Ce qu'une personne a jugé ainsi au carnet ; ``unjudged`` : ce qui attend encore
    #: un avis. Un avis vaut pour toute chaîne qui lit pareil au même endroit.
    statuses: tuple[Status, ...] = ()
    unjudged: bool = False
    #: ``edits`` : les plus lourds d'abord, occurrences ou groupes ; ``distance`` : les
    #: mots lus les plus éloignés de celui de la VT.
    order: OccurrenceOrder = "text"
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
    #: Les mots entiers où elle tombe, et si le mot lu existe dans la VT du run
    #: (``None`` : aucune lettre).
    truth_word: str
    read_word: str
    attested: bool | None
    #: Les lettres que la forme n'explique pas entre ces deux mots ; ``None`` : ce ne
    #: sont pas deux mots seuls.
    word_distance: float | None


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
    store, meta = open_index(
        result_path, query.view, _named(query)
    )
    chosen = _selection(result_path, query)
    total, records = store.search(
        chosen,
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
        share=_share(store, query, chosen),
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
    référence → sortie, mot de la VT → mot lu, type, page ou pipeline), les plus
    fréquentes d'abord — ou les plus lourdes en éditions (``order="edits"``), ou les
    mots les plus éloignés (``order="distance"``)."""
    store, meta = open_index(
        result_path, query.view, _named(query)
    )
    chosen = _selection(result_path, query)
    total, groups = store.group(
        chosen,
        by,
        order=query.order,
        limit=query.limit,
        offset=query.offset,
        table="tolerated" if query.tolerated else "occurrences",
    )
    names = {
        "confusion": ("reference", "hypothesis"),
        "word": ("truth_word", "read_word"),
        "type": ("error_type",),
    }.get(by, (by,))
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
        share=_share(store, query, chosen),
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


def _named(query: OccurrenceQuery) -> tuple[str, ...]:
    """Toutes les chaînes que nomme une recherche : l'index doit les connaître."""
    return (*query.pipelines, *query.same_as, *query.unlike, *query.confirmed_by)


def every_occurrence(
    result_path: Path, query: OccurrenceQuery
) -> tuple[OccurrenceRow, ...]:
    """Toutes les occurrences de la sélection, sans page ni plafond."""
    rows: list[OccurrenceRow] = []
    offset: int | None = 0
    while offset is not None:
        page = search_occurrences(
            result_path, query.model_copy(update={"limit": MAX_LIMIT, "offset": offset})
        )
        rows.extend(page.rows)
        offset = page.next_offset
    return tuple(rows)


def occurrences_csv(result_path: Path, query: OccurrenceQuery) -> str:
    """Toute la sélection en CSV (UTF-8, ``,``), une occurrence par ligne."""
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=list(OccurrenceRow.model_fields), lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(row.model_dump() for row in every_occurrence(result_path, query))
    return buffer.getvalue()


def _share(
    store: ErrorIndexStore, query: OccurrenceQuery, selection: OccurrenceFilter
) -> TypeShare:
    """Combien d'occurrences de la sélection, hors filtre de type, sont
    ``other`` — et sur combien."""
    chosen = replace(selection, error_types=())
    table: Table = "tolerated" if query.tolerated else "occurrences"
    return TypeShare(
        unclassified=store.count(replace(chosen, error_types=(OTHER,)), table=table),
        occurrences=store.count(chosen, table=table),
    )


def _selection(result_path: Path, query: OccurrenceQuery) -> OccurrenceFilter:
    """Le filtre du stockage : une nature y devient les types qui la portent, un
    avis les occurrences qui l'ont reçu."""
    if query.tolerated and (query.statuses or query.unjudged):
        raise ErrorIndexError("une différence tolérée ne se juge pas : aucun avis.")
    return OccurrenceFilter(
        view=query.view,
        pipelines=query.pipelines,
        documents=query.documents,
        kinds=query.kinds,
        error_types=_types(query),
        reference=query.reference,
        hypothesis=query.hypothesis,
        truth_word=query.truth_word,
        read_word=query.read_word,
        contains=query.contains,
        same_as=query.same_as,
        unlike=query.unlike,
        confirmed_by=query.confirmed_by,
        attested=query.attested,
        among=judged_occurrences(result_path, query.statuses)
        if query.statuses
        else None,
        outside=judged_occurrences(result_path, STATUSES) if query.unjudged else (),
    )


def _types(query: OccurrenceQuery) -> tuple[str, ...]:
    """Les types demandés, restreints aux natures demandées ; une intersection vide
    ne choisit rien — jamais tout."""
    types = load_error_types()
    known = types.of_nature(*NATURES)
    if unknown := [t for t in query.error_types if t not in known]:
        raise ErrorIndexError(
            f"type(s) d'erreur inconnu(s) : {unknown} (connus : {', '.join(known)})."
        )
    if not query.natures:
        return query.error_types
    named = types.of_nature(*query.natures)
    kept = tuple(t for t in named if not query.error_types or t in query.error_types)
    return kept or (NO_TYPE,)


__all__ = [
    "MAX_LIMIT",
    "GroupPage",
    "GroupRow",
    "IndexDescription",
    "OccurrencePage",
    "OccurrenceQuery",
    "OccurrenceRow",
    "TypeShare",
    "describe_index",
    "every_occurrence",
    "group_occurrences",
    "occurrences_csv",
    "search_occurrences",
]
