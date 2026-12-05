"""La géométrie des pages les plus coûteuses (QC segmentation Q9b, D-330) : relue
après le tri, plafonnée, aux proportions de la page."""

from __future__ import annotations

from pathlib import Path

from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef
from cinoc.domain.evaluation import EvaluationView
from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    Region,
)
from cinoc.evaluation.analysis import Analysis
from cinoc.evaluation.overlays import (
    MAX_BOXES,
    OVERLAY_PAGES,
    _layer,
    overlays_analysis,
)
from cinoc.evaluation.qc_payloads import (
    PageTriage,
    SegmentationOverlaysPayload,
    SegmentationTriagePayload,
)
from tests.reports.test_qc_tables import _result


def _payload(tmp_path: Path) -> SegmentationOverlaysPayload:
    (analysis,) = [
        a
        for a in _result(tmp_path).analyses
        if a.payload.kind == "segmentation_overlays"
    ]
    assert isinstance(analysis.payload, SegmentationOverlaysPayload)
    return analysis.payload


def test_the_costliest_page_carries_the_truth_and_the_kept_layers(
    tmp_path: Path,
) -> None:
    (page,) = _payload(tmp_path).pages
    assert page.document_id == "btv1b123/f5" and page.label == "resegment"
    truth, kept = page.layers
    assert (truth.role, kept.role, kept.name) == ("truth", "kept", "GG")
    # Page 1000 × 1000 : repère inchangé ; la VT a deux lignes, GG une.
    assert truth.height == 1000
    assert truth.boxes == ((50, 100, 450, 140), (50, 160, 450, 200))
    assert kept.boxes == ((50, 100, 450, 140),)


def _triage(n: int) -> Analysis:
    pages = tuple(
        PageTriage(document_id=f"p{k}", label="keep", cost=k / 100) for k in range(n)
    )
    return Analysis(scope="corpus", view="structure", payload=SegmentationTriagePayload(
        metric="cer", kept="GG", ideal="VV", threshold=0.02, confidence=0.95,
        pages=pages,
    ))  # fmt: skip


def test_only_the_costliest_pages_are_read() -> None:
    analysis = overlays_analysis(
        _triage(OVERLAY_PAGES + 3),
        EvaluationView(name="structure", candidate_types=frozenset()),
        CorpusSpec(name="c", documents=(DocumentRef(id="p0"),)),
        {},
        {},
    )
    assert analysis is not None
    payload = analysis.payload
    assert isinstance(payload, SegmentationOverlaysPayload)
    assert [p.document_id for p in payload.pages][0] == f"p{OVERLAY_PAGES + 2}"
    assert len(payload.pages) == OVERLAY_PAGES


def test_layers_keep_the_page_proportions_and_are_capped(tmp_path: Path) -> None:
    lines = tuple(
        Line(text="x", geometry=Geometry(bbox=BBox(x=0, y=k, width=2000, height=1)))
        for k in range(MAX_BOXES + 1)
    )
    layout = CanonicalLayout(pages=(LayoutPage(
        width=2000, height=3000, regions=(Region(id="r", lines=lines),),
    ),))  # fmt: skip
    path = tmp_path / "l.json"
    path.write_bytes(layout.model_dump_json().encode())
    layer = _layer("GG", "kept", str(path))
    assert layer is not None
    assert layer.height == 1500 and layer.boxes[0] == (0, 0, 1000, 0)
    assert len(layer.boxes) == MAX_BOXES and layer.truncated


def test_an_unreadable_output_loses_its_layer_only(tmp_path: Path) -> None:
    assert _layer("GG", "kept", str(tmp_path / "absent.json")) is None
