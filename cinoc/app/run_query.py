"""Interroger un run (couche 6) : la capacité que la CLI, le web et MCP lisent.

Un ``RunResult`` se lit aujourd'hui par son rapport, qui choisit ce qu'il montre.
Un agent, ou une personne au terminal, a besoin de **demander** : « les vingt
pages où ce moteur perd le plus », « tout ce que dit le run sur cette page ».
Ce module répond, sans rien calculer qui ne soit déjà dans le ``RunResult`` :
il **trie et filtre des observations publiées**, il n'en fabrique aucune
(``CLAUDE.md`` § 12). Ce n'est pas une lentille d'analyse (§ 8.4) : aucune
lecture n'y est figée, la question est celle de l'appelant.

Chaque nombre rendu porte sa **provenance** : le run, la vue, la métrique, le
pipeline et le nombre d'observations qui le fondent (``support``) — un agent ne
cite jamais un chiffre sans dire d'où il vient (station, G1, D-405).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cinoc.domain.errors import CinocError
from cinoc.evaluation.result import MetricScore, RunDocumentResult, RunResult

#: Lignes rendues au plus par page de résultats : un agent lit par pages.
MAX_LIMIT = 500


class RunQueryError(CinocError):
    """La question ne désigne rien dans ce run (vue, métrique, document)."""


class AggregateRow(BaseModel):
    """Un agrégat publié : (pipeline, vue, métrique), sa valeur et ses effectifs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str
    view: str
    metric: str
    value: float | None
    #: Observations dont la statistique entre dans l'agrégat (« n notés »).
    support: int | None
    #: Observations attendues (« n attendus ») : l'écart est ce qui a été écarté.
    expected: int | None
    macro: float | None


class RunOverview(BaseModel):
    """Ce qu'un run contient et ses agrégats principaux."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    corpus: str
    n_documents: int
    failure_policy: str
    pipelines: tuple[str, ...]
    views: dict[str, tuple[str, ...]]
    aggregates: tuple[AggregateRow, ...]
    #: Unités (pipeline × document) qui n'ont pas abouti, par pipeline.
    failed_units: dict[str, int]


class ObservationRow(BaseModel):
    """Une observation publiée : un document, sous un pipeline, une vue, une
    métrique."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document: str
    pipeline: str
    view: str
    metric: str
    value: float | None
    #: Pourquoi ``value`` manque quand elle manque (axe, motif) — jamais un zéro.
    absent: str | None
    observation_id: str | None
    stratum: str | None
    cluster: str | None


class ObservationQuery(BaseModel):
    """Une question sur les observations d'un run. Tout est facultatif, sauf la
    métrique quand on trie : on ne trie pas des valeurs de métriques mêlées."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    view: str | None = None
    metric: str | None = None
    pipelines: tuple[str, ...] = ()
    documents: tuple[str, ...] = ()
    stratum: str | None = None
    order: Literal["asc", "desc"] | None = None
    limit: int = Field(default=50, ge=1, le=MAX_LIMIT)
    offset: int = Field(default=0, ge=0)

    @property
    def asks_anything(self) -> bool:
        """Vrai si la question filtre, trie ou pagine : sans rien de cela, la
        réponse est la vue d'ensemble du run (:func:`answer`)."""
        return self != ObservationQuery(limit=self.limit)


class ObservationPage(BaseModel):
    """Une page de réponse : les lignes, le total, et où reprendre."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    total: int
    rows: tuple[ObservationRow, ...]
    next_offset: int | None


class UnitOutcomeRow(BaseModel):
    """L'issue d'une unité (pipeline × document) et celle de chaque étape."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    outcome: str
    reason: str | None
    message: str | None
    steps: tuple[tuple[str, str], ...]


class DocumentDetail(BaseModel):
    """Tout ce que le run publie sur un document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    document: str
    image_ref: str | None
    stratum: str | None
    cluster: str | None
    observations: tuple[ObservationRow, ...]
    #: Par pipeline : l'issue de l'unité (``ok``, ``failed``…), son motif et ses
    #: étapes, telles que le run les a consignées.
    outcomes: dict[str, UnitOutcomeRow]


def run_overview(result: RunResult) -> RunOverview:
    """Les pipelines, les vues et leurs métriques, et l'agrégat principal de
    chaque (pipeline, vue) — celui que désigne la politique d'échec du run."""
    manifest = result.manifest
    aggregates = tuple(
        AggregateRow(
            pipeline=entry.pipeline,
            view=entry.view,
            metric=score.metric,
            value=score.value,
            support=score.support,
            expected=score.expected,
            macro=score.macro,
        )
        for entry in result.pipelines
        for score in result.principal_aggregate(entry)
    )
    failed: dict[str, int] = {}
    for usage in result.usage:
        if usage.outcome != "ok":
            failed[usage.pipeline] = failed.get(usage.pipeline, 0) + 1
    return RunOverview(
        run_id=manifest.run_id,
        corpus=manifest.corpus_name,
        n_documents=manifest.n_documents,
        failure_policy=manifest.failure_policy,
        pipelines=tuple(sorted({entry.pipeline for entry in result.pipelines})),
        views={view.name: tuple(view.metric_names) for view in manifest.view_specs},
        aggregates=aggregates,
        failed_units=failed,
    )


def query_observations(result: RunResult, query: ObservationQuery) -> ObservationPage:
    """Les observations qui répondent à ``query``, triées si elle le demande.

    Une vue, une métrique, un pipeline ou un document que le run ne connaît pas
    est refusé en le nommant (``RunQueryError``) : une faute de frappe ne rend
    pas une liste vide qui passerait pour une réponse. Sans tri, l'ordre est celui
    du run (déterministe). Trié, une observation sans valeur va en fin de liste,
    quel que soit le sens : elle n'est ni la meilleure ni la pire."""
    check_query_names(result, query)
    if query.order is not None and query.metric is None:
        raise RunQueryError("trier demande une métrique (--metric).")
    rows = [
        row
        for document in result.viewed_documents
        if _keeps(document, query)
        for row in _rows(document, query.metric)
    ]
    if query.order is not None:
        present = [r for r in rows if r.value is not None]
        absent = [r for r in rows if r.value is None]
        present.sort(
            key=lambda r: (r.value, r.document, r.pipeline),
            reverse=query.order == "desc",
        )
        rows = present + absent
    page = rows[query.offset : query.offset + query.limit]
    following = query.offset + len(page)
    return ObservationPage(
        run_id=result.manifest.run_id,
        total=len(rows),
        rows=tuple(page),
        next_offset=following if following < len(rows) else None,
    )


def document_detail(result: RunResult, document_id: str) -> DocumentDetail:
    """Toutes les observations d'un document, et l'issue de chaque unité."""
    entries = [d for d in result.documents if d.document_id == document_id]
    if not entries:
        raise RunQueryError(
            f"document {document_id!r} inconnu de ce run "
            f"({_known(d.document_id for d in result.documents)})."
        )
    first = entries[0]
    outcomes = {
        usage.pipeline: UnitOutcomeRow(
            outcome=usage.outcome,
            reason=usage.reason,
            message=usage.message,
            steps=tuple((step.step_id, step.outcome) for step in usage.steps),
        )
        for usage in result.usage
        if usage.document_id == document_id
    }
    return DocumentDetail(
        run_id=result.manifest.run_id,
        document=document_id,
        image_ref=first.image_ref,
        stratum=first.stratum,
        cluster=first.cluster,
        observations=tuple(
            row for entry in entries for row in _rows(entry, metric=None)
        ),
        outcomes=outcomes,
    )


def answer(
    result: RunResult,
    query: ObservationQuery,
    *,
    document: str | None = None,
) -> RunOverview | ObservationPage | DocumentDetail:
    """La réponse que rendent les trois transports (CLI, web, MCP) : le détail
    d'un document s'il est nommé, sinon les observations si la question filtre,
    trie ou pagine, sinon la vue d'ensemble du run."""
    if document is not None:
        return document_detail(result, document)
    if query.asks_anything:
        return query_observations(result, query)
    return run_overview(result)


def _keeps(document: RunDocumentResult, query: ObservationQuery) -> bool:
    return (
        (query.view is None or document.view == query.view)
        and (not query.pipelines or document.pipeline in query.pipelines)
        and (not query.documents or document.document_id in query.documents)
        and (query.stratum is None or document.stratum == query.stratum)
    )


def _rows(document: RunDocumentResult, metric: str | None) -> list[ObservationRow]:
    return [
        ObservationRow(
            document=document.document_id,
            pipeline=document.pipeline,
            view=document.view,
            metric=score.metric,
            value=score.value,
            absent=_absence(score),
            observation_id=(
                None if score.observation_id is None else str(score.observation_id)
            ),
            stratum=document.stratum,
            cluster=document.cluster,
        )
        for score in document.scores
        if (metric is None or score.metric == metric)
        and score.applicability != "not_in_view"
    ]


def _absence(score: MetricScore) -> str | None:
    """Le motif d'une valeur absente : l'axe qui l'a écartée, ou le scalaire
    indéfini. ``None`` quand la valeur est là."""
    if score.value is not None:
        return None
    for axis in (score.applicability, score.availability, score.validity):
        if axis is not None and axis not in ("applicable", "available", "valid"):
            return str(axis)
    return None if score.scalar_reason is None else str(score.scalar_reason)


def check_query_names(result: RunResult, query: ObservationQuery) -> None:
    """Refuse, en le nommant, une vue, une métrique, un pipeline ou un document
    que ``result`` ne connaît pas (``RunQueryError``)."""
    views = {view.name: view for view in result.manifest.view_specs}
    if query.view is not None and query.view not in views:
        raise RunQueryError(f"vue {query.view!r} inconnue ({_known(views)}).")
    if query.metric is not None:
        metrics = {
            name
            for name_view, view in views.items()
            if query.view in (None, name_view)
            for name in view.metric_names
        }
        if query.metric not in metrics:
            raise RunQueryError(
                f"métrique {query.metric!r} absente de "
                f"{'la vue ' + repr(query.view) if query.view else 'ce run'} "
                f"({_known(metrics)})."
            )
    pipelines = {entry.pipeline for entry in result.pipelines}
    unknown = [p for p in query.pipelines if p not in pipelines]
    if unknown:
        raise RunQueryError(f"pipeline(s) inconnu(s) {unknown} ({_known(pipelines)}).")
    documents = {d.document_id for d in result.documents}
    missing = [d for d in query.documents if d not in documents]
    if missing:
        raise RunQueryError(f"document(s) inconnu(s) {missing[:5]}.")


def _known(names: Iterable[str]) -> str:
    listed = sorted(names)
    shown = ", ".join(repr(n) for n in listed[:8])
    return f"connus : {shown}{' …' if len(listed) > 8 else ''}"


__all__ = [
    "MAX_LIMIT",
    "AggregateRow",
    "DocumentDetail",
    "ObservationPage",
    "ObservationQuery",
    "ObservationRow",
    "RunOverview",
    "RunQueryError",
    "UnitOutcomeRow",
    "answer",
    "check_query_names",
    "document_detail",
    "query_observations",
    "run_overview",
]
