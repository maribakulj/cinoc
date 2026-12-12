"""Une unité notée, rangée pour l'index des erreurs (couche 6) : ses occurrences,
ses lignes et les textes comparés.

Deux façons de noter un texte, donc deux lectures, vers les **mêmes**
enregistrements :

- au **CER** (``cer``), la vue compare deux textes entiers : :func:`text_unit` ;
- au **CER par région** (``reference_region_cer``, ``reference_group_cer``), elle
  compare une paire de textes par région de la VT : :func:`region_unit` (D-416).
  Les paires viennent de la métrique elle-même (``region_pairs``) ; l'unité les
  range bout à bout, séparées par une ligne vide, des deux côtés.

Les comptes retombent exactement sur la statistique publiée, ou l'unité est
refusée (``EvaluationError``).
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import partial

from cinoc.adapters.storage.error_index_store import (
    OccurrenceRecord,
    TextRecord,
    UnitRecord,
)
from cinoc.app.error_types import ErrorTypes
from cinoc.app.ground_truth_lines import GroundTruthLines
from cinoc.domain.evaluation import EvaluationView
from cinoc.domain.layout import Line
from cinoc.evaluation.context import ScoredTexts
from cinoc.evaluation.occurrences import (
    Occurrence,
    check_counts,
    line_starts,
    occurrences,
    tolerated,
)
from cinoc.evaluation.region_attribution import RegionPair
from cinoc.evaluation.representations import prepare_text
from cinoc.evaluation.statistics import EditCounts, ErrorCounts
from cinoc.formats._geometry import Box, geometry_box

#: Ce qui sépare, dans les textes rangés, une région de la suivante : hors de
#: toute paire comparée, donc de toute occurrence.
REGION_SEPARATOR = "\n\n"

UnitKey = tuple[str, str, str]


@dataclass(frozen=True)
class IndexedUnit:
    """Ce que l'index range d'une unité."""

    unit: UnitRecord
    text: TextRecord
    found: list[OccurrenceRecord]
    folded: list[OccurrenceRecord] = field(default_factory=list)


def text_unit(
    key: UnitKey,
    observation_id: str | None,
    stat: EditCounts,
    scored: ScoredTexts,
    *,
    view: EvaluationView,
    types: ErrorTypes,
    page: GroundTruthLines | None,
) -> IndexedUnit:
    """L'unité notée au CER : les éditions des deux textes entiers."""
    blocks = occurrences(scored.reference, scored.hypothesis)
    check_counts(blocks, stat)
    fold = partial(prepare_text, view=view)
    raw_reference = scored.raw_reference
    starts = None if raw_reference is None else line_starts(raw_reference, fold)
    # La ligne k du texte noté est la ligne k de l'ALTO seulement si la vue
    # a noté **ce** texte, avant son profil (zones exclues comprises).
    on_image = starts is not None and page is not None and page.text == raw_reference
    folded: list[OccurrenceRecord] = []
    if raw_reference is not None and scored.raw_hypothesis is not None:
        raw_starts = line_starts(raw_reference, str) or (0,)
        folded = [
            _record(
                key,
                o,
                line=_line_of(raw_starts, o),
                rule=_rule(view),
                types=types,
            )
            for o in tolerated(raw_reference, scored.raw_hypothesis, fold)
        ]
    return IndexedUnit(
        unit=UnitRecord(
            *key,
            observation_id,
            stat.substitutions,
            stat.deletions,
            stat.insertions,
            stat.reference_length,
            starts is not None,
            on_image,
        ),
        text=TextRecord(*key, scored.reference, scored.hypothesis),
        found=[
            _record(
                key,
                o,
                line=None if starts is None else _line_of(starts, o),
                rule=None,
                types=types,
            )
            for o in blocks
        ],
        folded=folded,
    )


def region_unit(
    key: UnitKey,
    observation_id: str | None,
    stat: ErrorCounts,
    pairs: tuple[RegionPair, ...],
    *,
    types: ErrorTypes,
    page: GroundTruthLines | None,
) -> IndexedUnit:
    """L'unité notée au CER par région : les éditions de chaque paire, à leur
    place dans les textes mis bout à bout. La métrique compare les textes bruts
    de la mise en page, sans profil : aucune différence n'y est tolérée.

    La ligne d'une occurrence est celle de la VT **reconnue** à sa boîte et à son
    texte ; si une seule ligne de l'unité ne l'est pas, aucune ne l'est."""
    numbers = _line_numbers(page)
    located = page is not None and all(
        (pair.lines or not pair.reference)
        and all(_number(line, numbers) for line in pair.lines if line.text)
        for pair in pairs
    )
    blocks: list[Occurrence] = []
    lines: list[int | None] = []
    ref_at = hyp_at = 0
    for pair in pairs:
        starts, at = [], 0
        for line in pair.lines:
            starts.append(at)
            at += len(line.text) + 1
        for o in occurrences(pair.reference, pair.hypothesis):
            lines.append(
                _number(pair.lines[_line_of(starts, o) - 1], numbers)
                if located and starts
                else None
            )
            blocks.append(
                o.model_copy(
                    update={
                        "rank": len(blocks),
                        "ref_start": o.ref_start + ref_at,
                        "ref_end": o.ref_end + ref_at,
                        "hyp_start": o.hyp_start + hyp_at,
                        "hyp_end": o.hyp_end + hyp_at,
                    }
                )
            )
        ref_at += len(pair.reference) + len(REGION_SEPARATOR)
        hyp_at += len(pair.hypothesis) + len(REGION_SEPARATOR)
    check_counts(blocks, stat)
    return IndexedUnit(
        unit=UnitRecord(
            *key,
            observation_id,
            sum(o.substitutions for o in blocks),
            sum(o.deletions for o in blocks),
            sum(o.insertions for o in blocks),
            stat.reference_length,
            located,
            located,
        ),
        text=TextRecord(
            *key,
            REGION_SEPARATOR.join(pair.reference for pair in pairs),
            REGION_SEPARATOR.join(pair.hypothesis for pair in pairs),
        ),
        found=[
            _record(key, o, line=line, rule=None, types=types)
            for o, line in zip(blocks, lines, strict=True)
        ],
    )


def _line_of(starts: Sequence[int], occurrence: Occurrence) -> int:
    """La ligne (à partir de 1) où tombe ``occurrence``. Une ligne perdue commence,
    dans l'alignement, par le séparateur qui la précède : elle est rangée à elle,
    pas à la ligne d'avant (D-416, D-418)."""
    at = occurrence.ref_start
    for char in occurrence.reference[:-1]:
        if not (char.isspace() and at + 1 in starts):
            break
        at += 1
    return bisect_right(starts, at)


def _line_numbers(page: GroundTruthLines | None) -> dict[tuple[Box, str], int]:
    """(boîte, texte) → rang (à partir de 1) de chaque ligne de la VT."""
    if page is None:
        return {}
    numbers: dict[tuple[Box, str], int] = {}
    for rank, known in enumerate(
        zip(page.boxes, page.text.split("\n"), strict=True), start=1
    ):
        numbers.setdefault(known, rank)
    return numbers


def _number(line: Line, numbers: dict[tuple[Box, str], int]) -> int | None:
    box = geometry_box(line.geometry)
    return None if box is None else numbers.get((box, line.text))


def _record(
    key: UnitKey,
    occurrence: Occurrence,
    *,
    line: int | None,
    rule: str | None,
    types: ErrorTypes,
) -> OccurrenceRecord:
    return OccurrenceRecord(
        *key,
        **occurrence.model_dump(),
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


__all__ = ["REGION_SEPARATOR", "IndexedUnit", "UnitKey", "region_unit", "text_unit"]
