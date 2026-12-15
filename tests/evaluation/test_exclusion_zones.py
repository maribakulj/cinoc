"""Zones exclues d'une vérité terrain (QC segmentation, Q3b, D-322).

Une VT partielle n'est pas une erreur de la segmentation jugée : ce que son
producteur a laissé de côté (zone non transcrite, ornement, illustration) se
déclare dans un fichier facultatif, et en sort **des deux côtés** — ni ligne
manquée, ni ligne en trop. Une page entière refusée n'est pas mesurée
(``gt_refused``), elle n'est pas notée zéro.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    OrderGroup,
    Region,
)
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.exclusions import apply_exclusions
from cinoc.evaluation.metrics.lines import line_detection, line_spurious_rate
from cinoc.formats.exclusions import ExclusionsError, ExclusionZones, read_exclusions


def _box(x: int, y: int, w: int, h: int) -> Geometry:
    return Geometry(bbox=BBox(x=x, y=y, width=w, height=h))


def _page(*regions: Region, width: int = 1000, height: int = 1500) -> CanonicalLayout:
    return CanonicalLayout(
        pages=(
            LayoutPage(
                width=width,
                height=height,
                regions=regions,
                reading_order=tuple(r.id for r in regions),
            ),
        )
    )


def _zones(tmp_path: Path, payload: object) -> Path:
    path = tmp_path / "p.exclusions.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


_ZONE = {
    "width": 1000,
    "height": 1500,
    "zones": [{"box": [0, 1000, 1000, 1500], "reason": "illustration"}],
}


def test_a_valid_file_is_read(tmp_path: Path) -> None:
    zones = read_exclusions(_zones(tmp_path, _ZONE))
    assert isinstance(zones, ExclusionZones)
    assert zones.boxes() == ((0, 1000, 1000, 1500),)
    assert zones.refused is False


def test_a_polygon_zone_is_reduced_to_its_box(tmp_path: Path) -> None:
    payload = {
        "width": 10,
        "height": 10,
        "zones": [{"polygon": [[1, 2], [5, 1], [4, 6]]}],
    }
    assert read_exclusions(_zones(tmp_path, payload)).boxes() == ((1, 1, 5, 6),)


@pytest.mark.parametrize(
    "payload",
    [
        {"zones": []},  # sans repère
        {"width": 0, "height": 10, "zones": []},
        {"width": 10, "height": 10, "zones": [{"box": [5, 5, 1, 1]}]},  # boîte vide
        {"width": 10, "height": 10, "zones": [{"box": [0, 0, 1]}]},
        {
            "width": 10,
            "height": 10,
            "zones": [{"box": [0, 0, 1, 1], "polygon": [[0, 0]]}],
        },
        {"width": 10, "height": 10, "zones": [{}]},
        {"width": 10, "height": 10, "zones": [], "bogus": 1},
        [1, 2],
    ],
)
def test_an_invalid_file_is_refused(tmp_path: Path, payload: object) -> None:
    with pytest.raises(ExclusionsError):
        read_exclusions(_zones(tmp_path, payload))


def test_unreadable_json_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "p.exclusions.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ExclusionsError):
        read_exclusions(path)


def test_what_a_zone_covers_leaves_both_sides(tmp_path: Path) -> None:
    """Une ligne de la VT et une ligne de la sortie dans la zone : ni manquée ni en
    trop ; le reste est mesuré comme avant."""
    zones = read_exclusions(_zones(tmp_path, _ZONE))
    kept = Line(text="garde", geometry=_box(100, 100, 800, 40))
    gt = _page(
        Region(id="a", geometry=_box(90, 90, 820, 60), lines=(kept,)),
        Region(
            id="b",
            geometry=_box(90, 1090, 820, 60),
            lines=(Line(text="non transcrite", geometry=_box(100, 1100, 800, 40)),),
        ),
    )
    hyp = _page(
        Region(id="x", geometry=_box(90, 90, 820, 60), lines=(kept,)),
        Region(
            id="y",
            geometry=_box(90, 1090, 820, 400),
            lines=(Line(text="bruit", geometry=_box(100, 1200, 800, 40)),),
        ),
    )
    gt_x, hyp_x = apply_exclusions(gt, zones), apply_exclusions(hyp, zones)
    assert [r.id for r in gt_x.pages[0].regions] == ["a"]
    assert gt_x.pages[0].reading_order == ("a",)
    ctx = DocContext(document_id="d", reference=gt_x, hypothesis=hyp_x)
    detection = line_detection.fn(ctx)
    assert detection is not None and (
        detection.stat.tp,
        detection.stat.fp,
        detection.stat.fn,
    ) == (1, 0, 0)
    spurious = line_spurious_rate.fn(ctx)
    assert spurious is not None and spurious.stat.count == 0


def test_zones_follow_the_page_frame(tmp_path: Path) -> None:
    """Les zones sont dans le repère de la VT ; une sortie deux fois plus grande y
    est ramenée."""
    zones = read_exclusions(_zones(tmp_path, _ZONE))
    hyp = _page(
        Region(
            id="y",
            geometry=_box(0, 2100, 2000, 200),
            lines=(Line(text="bruit", geometry=_box(100, 2200, 1600, 80)),),
        ),
        width=2000,
        height=3000,
    )
    assert apply_exclusions(hyp, zones).pages[0].regions == ()


def test_a_line_mostly_outside_the_zone_is_kept(tmp_path: Path) -> None:
    zones = read_exclusions(_zones(tmp_path, _ZONE))
    line = Line(
        text="à cheval", geometry=_box(100, 970, 800, 40)
    )  # 10 px sur 40 dedans
    page = _page(Region(id="a", lines=(line,)))
    assert apply_exclusions(page, zones).pages[0].regions[0].lines == (line,)


def test_nested_order_groups_lose_the_excluded_ids(tmp_path: Path) -> None:
    zones = read_exclusions(_zones(tmp_path, _ZONE))
    page = CanonicalLayout(
        pages=(
            LayoutPage(
                width=1000,
                height=1500,
                regions=(
                    Region(id="a", geometry=_box(0, 0, 100, 100)),
                    Region(id="b", geometry=_box(0, 1100, 100, 100)),
                ),
                reading_order=(OrderGroup(ordered=False, members=("a", "b")),),
            ),
        )
    )
    out = apply_exclusions(page, zones).pages[0]
    assert out.reading_order == (OrderGroup(ordered=False, members=("a",)),)


def test_a_multi_page_layout_is_refused(tmp_path: Path) -> None:
    zones = read_exclusions(_zones(tmp_path, _ZONE))
    page = _page(Region(id="a"))
    with pytest.raises(EvaluationError, match="une page"):
        apply_exclusions(page.model_copy(update={"pages": page.pages * 2}), zones)


# --------------------------------------------------------------------------- #
# Au scoring : les zones déclarées par la VT (``GroundTruthRef.exclusions``)
# --------------------------------------------------------------------------- #


def _scores(
    tmp_path: Path, zones: object | None, *, as_text: bool = False
) -> dict[str, object]:
    """Les scores d'une sortie de mise en page contre la VT de mise en page ;
    ``as_text`` : sous une vue qui projette les deux côtés en texte (``cer``)."""
    from datetime import UTC, datetime

    from cinoc.domain.artifacts import Artifact, ArtifactType
    from cinoc.domain.corpus import CorpusSpec
    from cinoc.domain.documents import DocumentRef, GroundTruthRef
    from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
    from cinoc.domain.projection import ProjectionSpec
    from cinoc.domain.run import RunManifest
    from cinoc.evaluation.registry import MetricRegistry, register_default_metrics
    from cinoc.evaluation.runner import evaluate_run
    from tests.declared_specs import declared_pipeline

    kept = Line(text="garde", geometry=_box(100, 100, 800, 40))
    gt = _page(
        Region(id="a", geometry=_box(90, 90, 820, 60), lines=(kept,)),
        Region(
            id="b",
            geometry=_box(90, 1090, 820, 200),
            lines=(Line(text="omise", geometry=_box(100, 1100, 800, 40)),),
        ),
    )
    hyp = _page(
        Region(id="x", geometry=_box(90, 90, 820, 60), lines=(kept,)),
        Region(
            id="y",
            geometry=_box(90, 1090, 820, 60),
            lines=(
                Line(text="lue", geometry=_box(100, 1100, 800, 40)),
                Line(text="bruit", geometry=_box(100, 1200, 800, 40)),
            ),
        ),
    )
    paths = {}
    for name, layout in (("gt", gt), ("hyp", hyp)):
        paths[name] = tmp_path / f"{name}.json"
        paths[name].write_bytes(layout.model_dump_json().encode())
    exclusions = None
    if zones is not None:
        exclusions = str(_zones(tmp_path, zones))
    document = DocumentRef(
        id="doc1",
        ground_truths=(
            GroundTruthRef(
                type=ArtifactType.LAYOUT, uri=str(paths["gt"]), exclusions=exclusions
            ),
        ),
    )
    fixed = datetime(2026, 1, 1, tzinfo=UTC)
    registry = MetricRegistry()
    register_default_metrics(registry)
    view = EvaluationView(
        name="structure",
        candidate_types=frozenset({ArtifactType.LAYOUT}),
        metric_names=("line_detection", "line_spurious_rate"),
    )
    if as_text:
        view = EvaluationView(
            name="texte",
            candidate_types=frozenset({ArtifactType.LAYOUT}),
            metric_names=("cer",),
            projections_by_source_type={
                ArtifactType.LAYOUT: ProjectionSpec(
                    source_type=ArtifactType.LAYOUT,
                    target_type=ArtifactType.RAW_TEXT,
                    projector_name="layout_to_text",
                )
            },
        )
    result = evaluate_run(
        corpus=CorpusSpec(name="c", documents=(document,)),
        evaluation=EvaluationSpec(views=(view,)),
        pipeline_outputs={
            "seg": {
                "doc1": {
                    "ocr": {
                        ArtifactType.LAYOUT: Artifact(
                            id="h",
                            document_id="doc1",
                            type=ArtifactType.LAYOUT,
                            uri=str(paths["hyp"]),
                        )
                    }
                }
            }
        },
        registry=registry,
        manifest=RunManifest(
            run_id="r", corpus_name="c", n_documents=1,
            pipeline_specs=(declared_pipeline("seg"),), code_version="1.0",
            started_at=fixed, completed_at=fixed,
        ),
    )  # fmt: skip
    (document_result,) = result.documents
    return {score.metric: score for score in document_result.scores}


def test_without_zones_the_omitted_block_counts(tmp_path: Path) -> None:
    scores = _scores(tmp_path, None)
    stat = scores["line_spurious_rate"].stat  # type: ignore[attr-defined]
    assert (stat.count, stat.total) == (1, 3)


def test_declared_zones_leave_both_sides_at_scoring(tmp_path: Path) -> None:
    scores = _scores(tmp_path, _ZONE)
    detection = scores["line_detection"].stat  # type: ignore[attr-defined]
    assert (detection.tp, detection.fp, detection.fn) == (1, 0, 0)
    spurious = scores["line_spurious_rate"].stat  # type: ignore[attr-defined]
    assert (spurious.count, spurious.total) == (0, 1)


def test_a_refused_page_is_not_measured(tmp_path: Path) -> None:
    scores = _scores(tmp_path, {**_ZONE, "refused": True})
    for score in scores.values():
        assert score.applicability == "gt_refused"  # type: ignore[attr-defined]
        assert score.stat is None  # type: ignore[attr-defined]


def test_unreadable_zones_make_the_truth_unreadable(tmp_path: Path) -> None:
    scores = _scores(tmp_path, {"zones": []})
    for score in scores.values():
        assert score.stat is None  # type: ignore[attr-defined]
        assert score.availability == "gt_unreadable"  # type: ignore[attr-defined]


def test_zones_leave_both_sides_before_a_projection_to_text(tmp_path: Path) -> None:
    """Une vue qui compare en texte deux mises en page (``layout_to_text``) : les
    zones sortent des deux côtés **avant** la projection, sinon le texte des zones
    compte (D-437). Sans zones, « omise » / « lue », « bruit » sont des erreurs."""
    (tmp_path / "brut").mkdir()
    (tmp_path / "zones").mkdir()
    raw = _scores(tmp_path / "brut", None, as_text=True)["cer"]
    assert raw.value > 0  # type: ignore[attr-defined]
    zoned = _scores(tmp_path / "zones", _ZONE, as_text=True)["cer"]
    assert zoned.availability == "available"  # type: ignore[attr-defined]
    stat = zoned.stat  # type: ignore[attr-defined]
    edits = stat.substitutions + stat.deletions + stat.insertions
    assert (edits, stat.reference_length) == (0, 5)
