"""La structure de l'index des erreurs (couche 6, I4, D-427) : ranger les zones et
les événements de lignes d'un run, et vérifier qu'ils ne contredisent pas le banc.

**H1** — comme les occurrences de texte (G2) : les paires des zones rangées
retombent **exactement** sur la statistique publiée de ``region_detection``
(``tp``, ``fp``, ``fn``) ; les événements de lignes sur celles des métriques de
lignes publiées (``line_split_rate``, ``line_merge_rate``, ``line_missed_char_rate``
en caractères, ``line_spurious_rate``, ``line_cross_region_rate``). Sinon l'index
est refusé et n'est pas écrit. Une unité dont ``region_detection`` n'est pas
applicable (filiation, niveau absent) n'a pas de zones ; une unité dont aucune
métrique de lignes ne l'est n'a pas d'événements.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping

from cinoc.adapters.storage.structure_index_store import LineEventRecord, ZoneRecord
from cinoc.app._indexed_unit import UnitKey
from cinoc.app._structure_unit import line_event_rows, zone_rows
from cinoc.domain.errors import CinocError
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.context import ScoredLayouts
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.statistics import MatchCounts, Proportion

#: La métrique sur laquelle retombent les zones.
ZONE_METRIC = "region_detection"
#: Métrique de lignes → l'événement qu'elle compte, et s'il se compte en
#: caractères de la VT plutôt qu'en lignes.
LINE_EVENT_METRICS: dict[str, tuple[str, bool]] = {
    "line_split_rate": ("split", False),
    "line_merge_rate": ("merged", False),
    "line_missed_char_rate": ("missed", True),
    "line_spurious_rate": ("spurious", False),
    "line_cross_region_rate": ("crossing", False),
}
STRUCTURE_METRICS = frozenset({ZONE_METRIC, *LINE_EVENT_METRICS})


class StructureMismatchError(CinocError):
    """Les zones ou les événements rangés ne retombent pas sur le run."""


def structure_views(spec: RunSpec) -> tuple[str, ...]:
    """Les vues dont l'index range la structure : celles qui notent
    ``region_detection`` ou une métrique d'événements de lignes."""
    return tuple(
        view.name
        for view in spec.evaluation.views
        if STRUCTURE_METRICS & set(view.metric_names)
    )


class StructureCollector:
    """Reçoit les mises en page notées pendant la re-notation (``scored_sink``) et
    en tire zones et événements, pour les vues de structure."""

    def __init__(self, spec: RunSpec) -> None:
        self._views = set(structure_views(spec))
        self.zones: dict[UnitKey, tuple[ZoneRecord, ...]] = {}
        self.events: dict[UnitKey, tuple[LineEventRecord, ...]] = {}

    def keep(self, scored: ScoredLayouts) -> None:
        if scored.view not in self._views:
            return
        key = (scored.view, scored.pipeline, scored.document)
        self.zones[key] = zone_rows(key, scored.context)
        self.events[key] = line_event_rows(key, scored.context)

    def checked(
        self, published: RunResult
    ) -> tuple[tuple[ZoneRecord, ...], tuple[LineEventRecord, ...]]:
        """Les zones et événements des unités que le run publie, vérifiés (H1)."""
        zones: list[ZoneRecord] = []
        events: list[LineEventRecord] = []
        for document in published.documents:
            key = (document.view, document.pipeline, document.document_id)
            if key[0] not in self._views:
                continue
            scores = {
                s.metric: s.stat
                for s in document.scores
                if s.applicability == "applicable" and s.metric in STRUCTURE_METRICS
            }
            if isinstance(stat := scores.get(ZONE_METRIC), MatchCounts):
                zones += _zones_of(key, self.zones.get(key), stat)
            lines = {m: s for m, s in scores.items() if m in LINE_EVENT_METRICS}
            if lines:
                events += _events_of(key, self.events.get(key), lines)
        return tuple(zones), tuple(events)


def _named(key: UnitKey) -> str:
    view, pipeline, document = key
    return f"vue {view!r}, pipeline {pipeline!r}, document {document!r}"


def _zones_of(
    key: UnitKey, rows: tuple[ZoneRecord, ...] | None, stat: MatchCounts
) -> tuple[ZoneRecord, ...]:
    if rows is None:
        raise StructureMismatchError(
            f"{_named(key)} : le run publie {ZONE_METRIC}, que la re-notation n'a "
            "pas relu — le cache n'est pas celui de ce run."
        )
    truth = sum(1 for z in rows if z.side == "truth")
    output = sum(1 for z in rows if z.side == "output")
    tp = sum(1 for z in rows if z.side == "output" and z.pair is not None)
    if (tp, output - tp, truth - tp) != (stat.tp, stat.fp, stat.fn):
        raise StructureMismatchError(
            f"{_named(key)} : les zones rangées ({tp}, {output - tp}, {truth - tp}) "
            f"ne retombent pas sur {ZONE_METRIC} ({stat.tp}, {stat.fp}, {stat.fn}) "
            "— l'index contredirait le banc."
        )
    return rows


def _events_of(
    key: UnitKey, rows: tuple[LineEventRecord, ...] | None, stats: Mapping[str, object]
) -> tuple[LineEventRecord, ...]:
    if rows is None:
        raise StructureMismatchError(
            f"{_named(key)} : le run publie des métriques de lignes, que la "
            "re-notation n'a pas relues — le cache n'est pas celui de ce run."
        )
    lines: Counter[str] = Counter()
    chars: Counter[str] = Counter()
    for row in rows:
        lines[row.event] += 1
        chars[row.event] += row.chars
    for metric, stat in sorted(stats.items()):
        event, in_chars = LINE_EVENT_METRICS[metric]
        found = (chars if in_chars else lines)[event]
        if isinstance(stat, Proportion) and found != stat.count:
            raise StructureMismatchError(
                f"{_named(key)} : {found} événement(s) {event!r} rangé(s), {metric} "
                f"en publie {stat.count} — l'index contredirait le banc."
            )
    return rows


__all__ = [
    "LINE_EVENT_METRICS",
    "STRUCTURE_METRICS",
    "ZONE_METRIC",
    "StructureCollector",
    "StructureMismatchError",
    "structure_views",
]
