"""Le CER par région de la VT (``reference_region_cer``, QC segmentation Q8, D-327) :
le coût d'une segmentation au texte, à reconnaisseur constant — tests à réponse
connue sur deux colonnes de deux lignes."""

from __future__ import annotations

from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    Region,
)
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.metrics.lines import reference_region_cer
from cinoc.evaluation.statistics import ErrorCounts


def _box(x: int, y: int, w: int = 400, h: int = 40) -> Geometry:
    return Geometry(bbox=BBox(x=x, y=y, width=w, height=h))


def _line(text: str, x: int, y: int, w: int = 400) -> Line:
    return Line(text=text, geometry=_box(x, y, w))


def _layout(*regions: Region) -> CanonicalLayout:
    return CanonicalLayout(
        pages=(LayoutPage(width=1000, height=1000, regions=regions),)
    )


def _column(rid: str, x: int, *texts: str) -> Region:
    return Region(
        id=rid,
        geometry=_box(x, 100, 400, 60 * len(texts)),
        lines=tuple(_line(t, x, 100 + 60 * k) for k, t in enumerate(texts)),
    )


#: Deux colonnes : 5 + 5 + 4 + 4 caractères, plus un saut de ligne par colonne.
_GT = _layout(_column("g", 50, "aaaaa", "bbbbb"), _column("d", 550, "cccc", "dddd"))


def _stat(hyp: CanonicalLayout, *, absent: bool = False) -> ErrorCounts | None:
    context = DocContext(
        document_id="p",
        reference=_GT,
        hypothesis=hyp,
        layout_text_level="absent" if absent else "present",
    )
    observation = reference_region_cer.fn(context)
    return None if observation is None else observation.stat  # type: ignore[return-value]


def test_the_ground_truth_against_itself_costs_nothing() -> None:
    assert _stat(_GT) == ErrorCounts(errors=0, reference_length=20)


def test_merged_columns_keep_their_text() -> None:
    """Un seul bloc pour les deux colonnes, lignes intactes : chaque ligne retrouve
    sa colonne, aucun caractère perdu (``region_cer`` les compterait tous)."""
    merged = Region(
        id="m",
        geometry=_box(40, 90, 920, 140),
        lines=(
            _line("aaaaa", 50, 100), _line("cccc", 550, 100),
            _line("bbbbb", 50, 160), _line("dddd", 550, 160),
        ),
    )  # fmt: skip
    assert _stat(_layout(merged)) == ErrorCounts(errors=0, reference_length=20)


def test_a_missed_line_costs_its_characters_and_its_join() -> None:
    hyp = _layout(_column("g", 50, "aaaaa"), _column("d", 550, "cccc", "dddd"))
    assert _stat(hyp) == ErrorCounts(errors=6, reference_length=20)


def test_a_line_across_both_columns_joins_one_of_them() -> None:
    """Une ligne qui traverse les deux colonnes (« aaaaa cccc ») rejoint la colonne
    qu'elle recouvre le plus : la gauche reçoit 5 caractères de trop, la droite en
    perd 4 et son saut de ligne."""
    across = _layout(
        Region(
            id="x",
            lines=(
                _line("aaaaa cccc", 50, 100, w=500),
                _line("bbbbb", 50, 160),
                _line("dddd", 550, 160),
            ),
        )
    )
    assert _stat(across) == ErrorCounts(errors=5 + 5, reference_length=20)


def test_lines_outside_the_ground_truth_blocks_are_not_judged() -> None:
    folio = Region(id="f", lines=(_line("12", 450, 900, w=100),))
    hyp = _layout(*_GT.pages[0].regions, folio)
    assert _stat(hyp) == ErrorCounts(errors=0, reference_length=20)


def test_a_segmenter_without_text_is_not_applicable() -> None:
    assert _stat(_GT, absent=True) is None
