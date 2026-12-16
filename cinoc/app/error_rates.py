"""Des taux d'erreur par type, et le taux recalculé sans certaines erreurs (couche 6).

Un taux dit combien ; il ne dit pas si ce sont des lettres fausses, des tirets d'une
autre forme ou des fautes de la VT. Ce module lit l'index des erreurs et rend, pour
chaque chaîne, la part de chaque type dans son taux, puis ce taux **sans** les erreurs
qu'on écarte :

- par type, ou par nature (toutes les conventions d'écriture) ;
- parce qu'une autre chaîne lit la même chose au même endroit : contre la VT, deux
  lectures indépendantes la rendent suspecte ;
- parce qu'une personne a jugé l'occurrence au carnet (« VT fausse », « tolérable »).

**Ce n'est pas une nouvelle mesure.** Le dénominateur et l'alignement restent ceux de
la mesure publiée ; on en retire des éditions. Rien d'écarté : le taux est exactement
celui du banc. Le taux réduit est une lecture exploratoire, pas un score à classer :
sous un profil qui replie ces différences, l'alignement changerait et le taux avec.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from cinoc.adapters.storage.error_index_store import TallyRecord, UnitRecord
from cinoc.app.error_index import ErrorIndexError, open_index
from cinoc.app.error_search import describe_index
from cinoc.app.error_types import NATURES, Nature, load_error_types
from cinoc.app.notebook import Status, judged_occurrences


class RatesQuery(BaseModel):
    """Ce qu'on regarde, et ce qu'on écarte ; tout est facultatif."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    #: ``None`` : la première vue indexée, nommée dans la réponse.
    view: str | None = None
    pipelines: tuple[str, ...] = ()
    documents: tuple[str, ...] = ()
    without_types: tuple[str, ...] = ()
    without_natures: tuple[Nature, ...] = ()
    #: Écarte ce qu'au moins une de ces chaînes (une autre) lit aussi.
    without_same_as: tuple[str, ...] = ()
    #: Écarte ce qu'une personne a jugé ainsi, chez toute chaîne qui lit pareil.
    without_statuses: tuple[Status, ...] = ()


class TypeRate(BaseModel):
    """La part d'un type dans le taux d'une chaîne."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    error_type: str
    nature: Nature
    occurrences: int
    edits: int
    #: Éditions sur longueur de la VT : ces parts somment au taux.
    share: float | None
    #: Les éditions écartées du taux réduit.
    dropped: int


class PipelineRates(BaseModel):
    """Une chaîne : son taux, son taux réduit, et ses types."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str
    documents: int
    reference_length: int
    edits: int
    #: Toutes les éditions sur toute la longueur ; ``None`` si la VT est vide.
    rate: float | None
    kept_edits: int
    kept_rate: float | None
    #: Documents sans aucune erreur, avant et après.
    clean: int
    kept_clean: int
    types: tuple[TypeRate, ...]


class RatesPage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    view: str
    metric: str
    #: Quelque chose est-il écarté ? Sinon ``kept_rate`` est le taux publié.
    reduced: bool
    pipelines: tuple[PipelineRates, ...]


def error_rates(result_path: Path, query: RatesQuery) -> RatesPage:
    """Les taux par type des chaînes de ``query``, et leur taux réduit."""
    index = describe_index(result_path)
    if query.view is None and not index.views:
        raise ErrorIndexError("aucune vue de ce run n'a d'occurrence de texte rangée.")
    view = index.views[0] if query.view is None else query.view
    store, _ = open_index(
        result_path, view, (*query.pipelines, *query.without_same_as)
    )
    types = load_error_types()
    known = types.of_nature(*NATURES)
    if unknown := [t for t in query.without_types if t not in known]:
        raise ErrorIndexError(f"type(s) d'erreur inconnu(s) : {unknown}.")
    units = [
        unit
        for unit in store.units()
        if unit.view == view
        and (not query.pipelines or unit.pipeline in query.pipelines)
        and (not query.documents or unit.document in query.documents)
    ]
    dropped = {*query.without_types, *types.of_nature(*query.without_natures)}
    by_pipeline: dict[str, list[TallyRecord]] = {}
    for record in store.tally(
        view,
        same_as=query.without_same_as,
        judged=judged_occurrences(result_path, query.without_statuses)
        if query.without_statuses
        else (),
    ):
        by_pipeline.setdefault(record.pipeline, []).append(record)
    return RatesPage(
        run_id=index.run_id,
        view=view,
        metric=index.metrics[view],
        reduced=bool(dropped or query.without_same_as or query.without_statuses),
        pipelines=tuple(
            _pipeline(
                pipeline,
                [u for u in units if u.pipeline == pipeline],
                by_pipeline.get(pipeline, ()),
                dropped,
            )
            for pipeline in dict.fromkeys(u.pipeline for u in units)
        ),
    )


def _pipeline(
    pipeline: str,
    units: list[UnitRecord],
    tally: Iterable[TallyRecord],
    dropped: Collection[str],
) -> PipelineRates:
    documents = {unit.document for unit in units}
    length = sum(unit.reference_length for unit in units)
    edits = sum(u.substitutions + u.deletions + u.insertions for u in units)
    found: dict[str, list[int]] = {}
    faulty: set[str] = set()
    still: set[str] = set()
    for record in tally:
        if record.document not in documents:
            continue
        out = record.shared or record.judged or record.error_type in dropped
        counts = found.setdefault(record.error_type, [0, 0, 0])
        counts[0] += record.occurrences
        counts[1] += record.edits
        counts[2] += record.edits if out else 0
        faulty.add(record.document)
        if not out:
            still.add(record.document)
    types = load_error_types()
    kept = edits - sum(counts[2] for counts in found.values())
    return PipelineRates(
        pipeline=pipeline,
        documents=len(documents),
        reference_length=length,
        edits=edits,
        rate=_rate(edits, length),
        kept_edits=kept,
        kept_rate=_rate(kept, length),
        clean=len(documents) - len(faulty),
        kept_clean=len(documents) - len(still),
        types=tuple(
            TypeRate(
                error_type=error_type,
                nature=types.nature(error_type),
                occurrences=counts[0],
                edits=counts[1],
                share=_rate(counts[1], length),
                dropped=counts[2],
            )
            for error_type, counts in sorted(
                found.items(), key=lambda item: (-item[1][1], item[0])
            )
        ),
    )


def _rate(edits: int, length: int) -> float | None:
    return edits / length if length else None


__all__ = ["PipelineRates", "RatesPage", "RatesQuery", "TypeRate", "error_rates"]
