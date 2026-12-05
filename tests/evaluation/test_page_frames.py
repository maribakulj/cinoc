"""Repères de page (QC segmentation, Q1) : deux pages appariées devraient décrire la
**même surface**. Une mise à l'échelle (autre résolution, autre unité) est neutre ;
des **proportions** différentes (recadrage, page tronquée) sont **signalées** —
qualificatif ``frame_mismatch`` — sans changer la valeur : le repère commun par axe
est un contrat (M8, ``tests/adversarial/CONTRATS.md``), l'exclusion d'une telle page
revient au contrôle du corpus.
"""

from __future__ import annotations

import pytest

from cinoc.domain.layout import BBox, CanonicalLayout, Geometry, LayoutPage, Region
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.metrics.layout import region_detection
from cinoc.evaluation.regions import (
    FRAME_ASPECT_TOLERANCE,
    frames_agree,
    localization,
    localization_qualifiers,
)


def _region(rid: str, x: int, y: int, w: int, h: int) -> Region:
    return Region(id=rid, geometry=Geometry(bbox=BBox(x=x, y=y, width=w, height=h)))


def _page(width: int, height: int, *regions: Region) -> LayoutPage:
    return LayoutPage(width=width, height=height, regions=regions)


def _doc(*pages: LayoutPage) -> CanonicalLayout:
    return CanonicalLayout(pages=pages)


def _score(ref: CanonicalLayout, hyp: CanonicalLayout) -> object:
    return region_detection.fn(
        DocContext(document_id="d", reference=ref, hypothesis=hyp)
    )


_REF = _page(
    1000, 1500, _region("a", 100, 100, 800, 600), _region("b", 100, 800, 800, 600)
)


def test_tolerance_is_declared_and_small() -> None:
    assert 0 < FRAME_ASPECT_TOLERANCE <= 0.02


@pytest.mark.parametrize(
    ("ref", "hyp", "agree"),
    [
        ((1000, 1500), (1000, 1500), True),
        ((4947, 6902), (2474, 3451), True),  # IIIF réduit de moitié, arrondi
        ((21000, 29700), (2480, 3508), True),  # mm10 contre pixels, A4
        ((1000, 1500), (1000, 1400), False),  # page tronquée en bas
        ((1000, 1500), (900, 1500), False),  # marge recadrée
    ],
)
def test_frames_agree(ref: tuple[int, int], hyp: tuple[int, int], agree: bool) -> None:
    assert frames_agree(ref, hyp) is agree


def test_scaled_page_is_measured() -> None:
    hyp = _page(
        500, 750, _region("x", 50, 50, 400, 300), _region("y", 50, 400, 400, 300)
    )
    score = _score(_doc(_REF), _doc(hyp))
    assert score is not None and score.value == pytest.approx(1.0)
    assert localization_qualifiers(_doc(_REF), _doc(hyp)) == ()


def test_mismatched_page_is_flagged_without_changing_the_value() -> None:
    hyp = _page(
        1000, 1400, _region("x", 100, 100, 800, 600), _region("y", 100, 800, 800, 600)
    )
    lost = localization(_doc(_REF), _doc(hyp))
    assert lost.frame_mismatch and lost.measurable
    assert not lost.reference and not lost.hypothesis  # pas une géométrie absente
    assert localization_qualifiers(_doc(_REF), _doc(hyp)) == ("frame_mismatch",)
    flagged = _score(_doc(_REF), _doc(hyp))
    # Même valeur que si personne n'avait regardé les proportions (contrat M8) :
    # la page reste mesurée dans le repère commun par axe.
    assert flagged is not None and flagged.stat.tp + flagged.stat.fn == 2


def test_only_the_mismatched_page_raises_the_flag() -> None:
    good = _page(
        1000, 1500, _region("x", 100, 100, 800, 600), _region("y", 100, 800, 800, 600)
    )
    assert localization_qualifiers(_doc(_REF), _doc(good)) == ()
    bad = _page(1000, 1200, _region("z", 0, 0, 10, 10))
    assert localization_qualifiers(_doc(_REF, _REF), _doc(good, bad)) == (
        "frame_mismatch",
    )
