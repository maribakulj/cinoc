"""Métriques de segmentation par ligne (QC segmentation, Q5, D-319) : tests **à
réponse connue** — partir d'une vérité terrain, la perturber de k façons connues,
et vérifier que chaque métrique compte exactement k."""

from __future__ import annotations

import pytest

from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    Region,
)
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.metrics.lines import (
    LINE_METRICS,
    line_cross_region_rate,
    line_detection,
    line_merge_rate,
    line_missed_char_rate,
    line_outside_reference_rate,
    line_split_rate,
    line_spurious_rate,
)
from cinoc.evaluation.statistics import MatchCounts, Proportion

_N = 10
_TEXT = "abcdefghij"  # 10 caractères par ligne


def _box(x: int, y: int, w: int, h: int = 40) -> Geometry:
    return Geometry(bbox=BBox(x=x, y=y, width=w, height=h))


def _gt_lines() -> list[Line]:
    return [
        Line(
            text=_TEXT,
            geometry=_box(100, 100 + 60 * k, 800),
            baseline=((100, 132 + 60 * k), (900, 132 + 60 * k)),
        )
        for k in range(_N)
    ]


def _layout(*regions: Region) -> CanonicalLayout:
    return CanonicalLayout(
        pages=(LayoutPage(width=1000, height=1500, regions=regions),)
    )


def _single(lines: list[Line]) -> CanonicalLayout:
    return _layout(Region(id="b", lines=tuple(lines)))


def _ctx(ref: CanonicalLayout, hyp: CanonicalLayout) -> DocContext:
    return DocContext(document_id="d", reference=ref, hypothesis=hyp)


def _stat(metric, ref, hyp):  # type: ignore[no-untyped-def]
    obs = metric.fn(_ctx(ref, hyp))
    return None if obs is None else obs.stat


def test_the_line_metrics_are_exported() -> None:
    assert {m.name for m in LINE_METRICS} == {
        "line_detection",
        "line_split_rate",
        "line_merge_rate",
        "line_missed_char_rate",
        "line_spurious_rate",
        "line_cross_region_rate",
        "line_outside_reference_rate",
        "baseline_deviation_rate",
        "line_misorder_rate",
        "reference_region_cer",
        "reference_group_cer",
    }


def test_identity_has_no_error() -> None:
    gt = _single(_gt_lines())
    assert _stat(line_detection, gt, gt) == MatchCounts(tp=_N, fp=0, fn=0)
    for metric in LINE_METRICS[1:]:
        stat = _stat(metric, gt, gt)
        if metric.name in {"reference_region_cer", "reference_group_cer"}:  # éditions
            assert stat.errors == 0
            continue
        assert isinstance(stat, Proportion) and stat.count == 0, metric.name


@pytest.mark.parametrize("k", [1, 3])
def test_deleted_lines_are_missed_with_their_characters(k: int) -> None:
    lines = _gt_lines()
    gt, hyp = _single(lines), _single(lines[k:])
    assert _stat(line_detection, gt, hyp) == MatchCounts(tp=_N - k, fp=0, fn=k)
    missed = _stat(line_missed_char_rate, gt, hyp)
    assert (missed.count, missed.total) == (k * len(_TEXT), _N * len(_TEXT))


@pytest.mark.parametrize("k", [1, 4])
def test_split_lines_are_counted(k: int) -> None:
    lines = _gt_lines()
    hyp: list[Line] = []
    for n, line in enumerate(lines):
        if n < k:
            y = 100 + 60 * n
            hyp += [
                Line(text="abcde", geometry=_box(100, y, 380)),
                Line(text="fghij", geometry=_box(520, y, 380)),
            ]
        else:
            hyp.append(line)
    split = _stat(line_split_rate, _single(lines), _single(hyp))
    assert (split.count, split.total) == (k, _N)
    assert _stat(line_merge_rate, _single(lines), _single(hyp)).count == 0


def test_stacked_lines_merged_into_one_box() -> None:
    lines = _gt_lines()
    merged = Line(text=_TEXT * 2, geometry=_box(100, 100, 800, 100))  # lignes 0 et 1
    merge = _stat(line_merge_rate, _single(lines), _single([merged, *lines[2:]]))
    assert (merge.count, merge.total) == (2, _N)


def test_spurious_lines_are_counted_on_the_hypothesis_side() -> None:
    lines = _gt_lines()
    noise = [Line(text="~", geometry=_box(100, 1300 + 50 * k, 300)) for k in range(2)]
    spurious = _stat(line_spurious_rate, _single(lines), _single([*lines, *noise]))
    assert (spurious.count, spurious.total) == (2, _N + 2)


def test_two_columns_merged_by_one_line_cross_regions() -> None:
    left = Region(id="g", lines=(Line(text="aaaa", geometry=_box(100, 100, 350)),))
    right = Region(id="d", lines=(Line(text="bbbb", geometry=_box(550, 100, 350)),))
    other = Region(id="x", lines=(Line(text="cccc", geometry=_box(100, 300, 800)),))
    gt = _layout(left, right, other)
    hyp = _single(
        [
            Line(text="aaaa bbbb", geometry=_box(100, 100, 800)),
            Line(text="cccc", geometry=_box(100, 300, 800)),
        ]
    )
    cross = _stat(line_cross_region_rate, gt, hyp)
    assert (cross.count, cross.total) == (1, 2)
    assert _stat(line_merge_rate, gt, hyp).count == 2


def test_no_localized_reference_line_is_not_applicable() -> None:
    gt = _single([Line(text="sans géométrie")])
    hyp = _single(_gt_lines())
    for metric in LINE_METRICS:
        assert _stat(metric, gt, hyp) is None, metric.name


def test_margin_lines_are_outside_not_spurious() -> None:
    """Une VT à blocs ne juge que leur intérieur : des lignes en marge sortent des
    lignes en trop et se comptent à part (Q3, D-320)."""
    lines = _gt_lines()
    block = Region(id="b", geometry=_box(90, 90, 820, 60 * _N), lines=tuple(lines))
    margin = [Line(text="12", geometry=_box(950, 100 + 200 * k, 30)) for k in range(3)]
    gt, hyp = _layout(block), _single([*lines, *margin])
    spurious = _stat(line_spurious_rate, gt, hyp)
    assert (spurious.count, spurious.total) == (0, _N)
    outside = _stat(line_outside_reference_rate, gt, hyp)
    assert (outside.count, outside.total) == (3, _N + 3)


# --------------------------------------------------------------------------- #
# Lignes de base et ordre des lignes (D-325)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("k", [1, 3])
def test_shifted_baselines_are_counted(k: int) -> None:
    """k lignes de base déplacées d'une demi-hauteur (20 px sur 40) comptent k ;
    un décalage de deux pixels ne compte pas."""
    from cinoc.evaluation.metrics.lines import baseline_deviation_rate

    lines = _gt_lines()
    hyp = [
        line.model_copy(
            update={
                "baseline": tuple(
                    (x, y + (20 if n < k else 2)) for x, y in line.baseline
                )
            }
        )
        for n, line in enumerate(lines)
    ]
    stat = _stat(baseline_deviation_rate, _single(lines), _single(hyp))
    assert (stat.count, stat.total) == (k, _N)


def test_without_baselines_the_deviation_is_not_applicable() -> None:
    from cinoc.evaluation.metrics.lines import baseline_deviation_rate

    lines = _gt_lines()
    bare = [line.model_copy(update={"baseline": ()}) for line in lines]
    assert _stat(baseline_deviation_rate, _single(lines), _single(bare)) is None


@pytest.mark.parametrize("k", [1, 3])
def test_k_adjacent_swaps_move_k_lines(k: int) -> None:
    from cinoc.evaluation.metrics.lines import line_misorder_rate

    lines = _gt_lines()
    hyp = list(lines)
    for n in range(k):  # échanges disjoints : (0,1), (2,3), (4,5)
        hyp[2 * n], hyp[2 * n + 1] = hyp[2 * n + 1], hyp[2 * n]
    stat = _stat(line_misorder_rate, _single(lines), _single(hyp))
    assert (stat.count, stat.total) == (k, _N)


def test_lines_of_different_regions_are_not_compared() -> None:
    """Deux régions de la VT, la sortie les donne dans l'ordre inverse : aucune
    ligne déplacée **dans** une région (l'ordre des régions est reading_order_tau)."""
    from cinoc.evaluation.metrics.lines import line_misorder_rate

    lines = _gt_lines()
    gt = _layout(
        Region(id="a", lines=tuple(lines[:5])), Region(id="b", lines=tuple(lines[5:]))
    )
    hyp = _single(lines[5:] + lines[:5])
    stat = _stat(line_misorder_rate, gt, hyp)
    assert (stat.count, stat.total) == (0, _N)
