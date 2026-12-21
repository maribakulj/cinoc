"""Une unité notée, rangée pour l'index des erreurs (couche 6) : ses occurrences,
ses lignes et les textes comparés.

Deux façons de noter un texte, donc deux lectures, vers les **mêmes**
enregistrements :

- au **CER** (``cer``), la vue compare deux textes entiers : :func:`text_unit` ;
- au **CER par région** (``reference_region_cer``, ``reference_group_cer``), elle
  compare une paire de textes par région de la VT : :func:`region_unit` (D-416).
  Les paires viennent de la métrique elle-même (``region_pairs``) ; l'unité les
  range bout à bout, séparées par une ligne vide, des deux côtés. Leurs textes
  sont préparés par le profil de la vue, ligne à ligne (D-435).

Les comptes retombent exactement sur la statistique publiée, ou l'unité est
refusée (``EvaluationError``).
"""

from __future__ import annotations

import json
import re
from bisect import bisect_right
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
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
from cinoc.evaluation.context import DocContext, ScoredTexts
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.occurrences import (
    Occurrence,
    check_counts,
    line_starts,
    occurrences,
    tolerated,
)
from cinoc.evaluation.region_attribution import RegionPair, layout_pairs
from cinoc.evaluation.representations import prepare_text, text_folder
from cinoc.evaluation.statistics import EditCounts, ErrorCounts
from cinoc.evaluation.word_shape import WordPair, whole_words
from cinoc.formats._geometry import Box, geometry_box
from cinoc.formats.text import graphemes

#: Ce qui sépare, dans les textes rangés, une région de la suivante : hors de
#: toute paire comparée, donc de toute occurrence.
REGION_SEPARATOR = "\n\n"

#: Une suite de lettres : ce qui fait un mot, sans chiffre ni ponctuation.
_LETTERS = re.compile(r"[^\W\d_]+")

UnitKey = tuple[str, str, str]


@dataclass(frozen=True)
class IndexedUnit:
    """Ce que l'index range d'une unité."""

    unit: UnitRecord
    text: TextRecord
    found: list[OccurrenceRecord]
    folded: list[OccurrenceRecord] = field(default_factory=list)


def _refuse_composed_graphemes(view: EvaluationView, scored: ScoredTexts) -> None:
    """Une vue au graphème dont un texte a un graphème de plusieurs points de code
    n'est pas indexable : l'index compte en points de code et ses comptes ne
    retomberaient pas sur le CER publié (D-455). Le refus dit pourquoi et le
    remède, au lieu d'un écart de comptes."""
    if view.character_unit != "grapheme":
        return
    for text in (scored.reference, scored.hypothesis):
        if not text.isascii() and len(graphemes(text)) != len(text):
            raise EvaluationError(
                f"vue {view.name!r}, document {scored.document!r} : caractère = "
                "graphème et le texte a des graphèmes de plusieurs points de code ; "
                "l'index des erreurs compte en points de code. Déclarer "
                "`character_unit: codepoint` sur la vue pour l'indexer."
            )


def text_unit(
    key: UnitKey,
    observation_id: str | None,
    stat: EditCounts,
    scored: ScoredTexts,
    *,
    view: EvaluationView,
    types: ErrorTypes,
    page: GroundTruthLines | None,
    words: frozenset[str],
) -> IndexedUnit:
    """L'unité notée au CER : les éditions des deux textes entiers."""
    _refuse_composed_graphemes(view, scored)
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
                texts=(raw_reference, scored.raw_hypothesis),
                words=words,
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
        text=TextRecord(
            *key,
            scored.reference,
            scored.hypothesis,
            json.dumps(
                []
                if starts is None or raw_reference is None
                else [
                    (k, start, start + len(fold(line)))
                    for k, (start, line) in enumerate(
                        zip(starts, raw_reference.split("\n"), strict=True), start=1
                    )
                ]
            ),
        ),
        found=[
            _record(
                key,
                o,
                line=None if starts is None else _line_of(starts, o),
                rule=None,
                types=types,
                texts=(scored.reference, scored.hypothesis),
                words=words,
            )
            for o in blocks
        ],
        folded=folded,
    )


@dataclass(frozen=True)
class RegionPairs:
    """Les paires de textes que compare la métrique, et les mêmes **avant** le
    profil de la vue (``None`` : rien à ranger à part)."""

    scored: tuple[RegionPair, ...]
    raw: tuple[RegionPair, ...] | None = None


def region_pairs_of(context: DocContext, *, grouped: bool) -> RegionPairs:
    """Les paires que compare la métrique, et les mêmes **avant** le profil de la
    vue (D-435) : de quoi ranger à part ce que le profil replie. L'appariement des
    régions est géométrique ; s'il diffère entre les deux, rien n'est rangé à part
    plutôt qu'à la mauvaise paire."""
    pairs = layout_pairs(context, grouped=grouped)
    if context.raw_layouts is None:
        return RegionPairs(pairs, None)
    reference, hypothesis = context.raw_layouts
    raw = layout_pairs(
        replace(context, reference=reference, hypothesis=hypothesis), grouped=grouped
    )
    same = [p.region_id for p in raw] == [p.region_id for p in pairs]
    return RegionPairs(pairs, raw if same else None)


def region_unit(
    key: UnitKey,
    observation_id: str | None,
    stat: ErrorCounts,
    pairs: RegionPairs,
    *,
    view: EvaluationView,
    types: ErrorTypes,
    page: GroundTruthLines | None,
    words: frozenset[str],
) -> IndexedUnit:
    """L'unité notée au CER par région : les éditions de chaque paire, à leur
    place dans les textes mis bout à bout. La métrique compare les textes de la
    mise en page sous le profil de la vue, ligne à ligne (D-435) : ce qu'il
    replie est rangé à part, comme en texte (G4).

    La ligne d'une occurrence est celle de la VT **reconnue** à sa boîte et à son
    texte ; si une seule ligne de l'unité ne l'est pas, aucune ne l'est."""
    fold = text_folder(view) or str
    numbers = _line_numbers(page, fold)
    located = page is not None and all(
        (pair.lines or not pair.reference)
        and all(_number(line, numbers) for line in pair.lines if line.text)
        for pair in pairs.scored
    )
    blocks, lines = _placed(pairs.scored, numbers if located else None, occurrences)
    check_counts(blocks, stat)
    joined = _joined(pairs.scored)
    folded: list[OccurrenceRecord] = []
    if pairs.raw is not None:
        found, at = _placed(
            pairs.raw,
            _line_numbers(page, str) if located else None,
            lambda reference, hypothesis: tolerated(reference, hypothesis, fold),
        )
        folded = [
            _record(
                key,
                o,
                line=line,
                rule=_rule(view),
                types=types,
                texts=_joined(pairs.raw),
                words=words,
            )
            for o, line in zip(found, at, strict=True)
        ]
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
            *joined,
            json.dumps(_region_spans(pairs.scored, numbers) if located else []),
        ),
        found=[
            _record(
                key, o, line=line, rule=None, types=types, texts=joined, words=words
            )
            for o, line in zip(blocks, lines, strict=True)
        ],
        folded=folded,
    )


def _joined(pairs: tuple[RegionPair, ...]) -> tuple[str, str]:
    """Les textes des paires mis bout à bout : VT, sortie."""
    return (
        REGION_SEPARATOR.join(pair.reference for pair in pairs),
        REGION_SEPARATOR.join(pair.hypothesis for pair in pairs),
    )


def truth_words(
    texts: Mapping[UnitKey, ScoredTexts], regions: Mapping[UnitKey, RegionPairs]
) -> dict[str, frozenset[str]]:
    """Vue → les mots de sa VT, sans casse : ce à quoi se compare un mot lu. Le
    lexique est celui du run, jamais un dictionnaire extérieur."""
    found: dict[str, set[str]] = {}
    for (view, _, _), scored in texts.items():
        found.setdefault(view, set()).update(_letters(scored.reference))
    for (view, _, _), pairs in regions.items():
        for pair in pairs.scored:
            found.setdefault(view, set()).update(_letters(pair.reference))
    return {view: frozenset(words) for view, words in found.items()}


def _letters(text: str) -> list[str]:
    return _LETTERS.findall(text.casefold())


def _region_spans(
    pairs: tuple[RegionPair, ...], numbers: dict[tuple[Box, str], int]
) -> list[tuple[int, int, int]]:
    """``(ligne de VT, début, fin)`` de chaque ligne non vide des paires, dans les
    textes mis bout à bout : les mêmes rangs que ceux de :func:`_placed`."""
    spans: list[tuple[int, int, int]] = []
    ref_at = 0
    for pair in pairs:
        at = ref_at
        for line in pair.lines:
            number = _number(line, numbers)
            if line.text and number is not None:
                spans.append((number, at, at + len(line.text)))
            at += len(line.text) + 1
        ref_at += len(pair.reference) + len(REGION_SEPARATOR)
    return spans


def _placed(
    pairs: tuple[RegionPair, ...],
    numbers: dict[tuple[Box, str], int] | None,
    find: Callable[[str, str], Sequence[Occurrence]],
) -> tuple[list[Occurrence], list[int | None]]:
    """Les occurrences que ``find`` trouve dans chaque paire, à leur place dans les
    textes mis bout à bout, et la ligne de la VT de chacune (``None`` sans
    ``numbers``)."""
    blocks: list[Occurrence] = []
    lines: list[int | None] = []
    ref_at = hyp_at = 0
    for pair in pairs:
        starts, at = [], 0
        for line in pair.lines:
            starts.append(at)
            at += len(line.text) + 1
        for o in find(pair.reference, pair.hypothesis):
            lines.append(
                _number(pair.lines[_line_of(starts, o) - 1], numbers)
                if numbers is not None and starts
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
    return blocks, lines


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


def _line_numbers(
    page: GroundTruthLines | None, fold: Callable[[str], str]
) -> dict[tuple[Box, str], int]:
    """(boîte, texte sous ``fold``) → rang (à partir de 1) de chaque ligne de la VT :
    une ligne de la mise en page notée porte son texte préparé (D-435)."""
    if page is None:
        return {}
    numbers: dict[tuple[Box, str], int] = {}
    for rank, (box, text) in enumerate(
        zip(page.boxes, page.text.split("\n"), strict=True), start=1
    ):
        numbers.setdefault((box, fold(text)), rank)
    return numbers


def _number(line: Line, numbers: dict[tuple[Box, str], int]) -> int | None:
    box = geometry_box(line.geometry)
    return None if box is None else numbers.get((box, line.text))


def word_pair(
    occurrence: Occurrence, texts: tuple[str, str], words: frozenset[str]
) -> WordPair:
    """Les mots entiers où tombe ``occurrence`` (VT, sortie) dans ``texts``, et si
    la sortie lit des mots de la VT du run : de quoi la classer."""
    reference, hypothesis = texts
    read = whole_words(hypothesis, occurrence.hyp_start, occurrence.hyp_end)
    letters = _letters(read)
    return WordPair(
        truth=whole_words(reference, occurrence.ref_start, occurrence.ref_end),
        read=read,
        known=all(word in words for word in letters) if letters else None,
    )


def _record(
    key: UnitKey,
    occurrence: Occurrence,
    *,
    line: int | None,
    rule: str | None,
    types: ErrorTypes,
    texts: tuple[str, str],
    words: frozenset[str],
) -> OccurrenceRecord:
    pair = word_pair(occurrence, texts, words)
    return OccurrenceRecord(
        *key,
        **occurrence.model_dump(),
        line=line,
        rule=rule,
        error_type=types.classify(occurrence, pair),
        truth_word=pair.truth,
        read_word=pair.read,
        attested=pair.known,
        word_distance=pair.distance,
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


__all__ = [
    "REGION_SEPARATOR",
    "IndexedUnit",
    "RegionPairs",
    "UnitKey",
    "region_pairs_of",
    "region_unit",
    "text_unit",
    "truth_words",
    "word_pair",
]
