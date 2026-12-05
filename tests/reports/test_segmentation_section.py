"""La section « Segmentation » du rapport (QC segmentation Q9a, D-329) : rendue
d'un vrai run, bilingue, présente seulement quand ses analyses le sont."""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.evaluation.qc_payloads import (
    PageTriage,
    SegmentationTriagePayload,
    StratumTriage,
)
from cinoc.reports.renderer import default_report_renderer
from cinoc.reports.section import SectionContext
from cinoc.reports.sections.segmentation import (
    TOP_PAGES,
    SegmentationSection,
    _histogram,
)
from tests.reports.test_qc_tables import _result

_ALL = ("region_attribution", "region_types")


def _render(tmp_path: Path, lang: str = "fr", **kwargs: object) -> str:
    html = SegmentationSection().render(
        _result(tmp_path, **kwargs),
        SectionContext(lang=lang),  # type: ignore[arg-type]
    )
    assert html is not None
    return html


def test_the_rule_strata_and_costliest_pages_are_shown(tmp_path: Path) -> None:
    html = _render(tmp_path, analyses=_ALL)
    # La règle, telle que déclarée : 2 points, niveau 95 %.
    assert "Resegmenter au-delà de <b>2,00 points</b>" in html
    assert "niveau 95 %" in html
    # La strate : une page, à resegmenter ; coût 6/11 = 54,55 points.
    assert "monographie" in html and "54,55" in html
    assert "<code>btv1b123/f5</code>" in html and "resegmenter" in html


def test_the_error_matrix_costs_the_missed_line(tmp_path: Path) -> None:
    """GG perd une ligne de la seule région : la ligne « manquées » porte la
    région, son CER (54,55 points) et son coût face à VV (54,55 points) ; la
    ligne « aucune » n'a pas de région."""
    html = _render(tmp_path, analyses=_ALL)
    assert "Coût de chaque type d'erreur" in html
    row = html.split("<td>manquées</td>", 1)[1].split("</tr>", 1)[0]
    assert row == ("<td>1</td><td>11</td><td>54,55</td><td>0,00</td><td>54,55</td>")


def test_missed_regions_by_type_are_shown(tmp_path: Path) -> None:
    assert "main_text" in _render(tmp_path, analyses=_ALL)


def test_english_report(tmp_path: Path) -> None:
    html = _render(tmp_path, lang="en", analyses=_ALL)
    assert "Resegment above <b>2.00 points</b>" in html
    assert "Cost of each error type" in html


def test_without_rule_there_is_no_triage_nor_cost(tmp_path: Path) -> None:
    html = _render(tmp_path, triage=False)
    assert "Tri des pages" not in html and "Coût de chaque type" not in html
    assert "Erreurs de segmentation" in html


def test_a_run_without_qc_analyses_has_no_section(tmp_path: Path) -> None:
    result = _result(tmp_path, triage=False, analyses=())
    assert SegmentationSection().render(result, SectionContext()) is None


def test_the_costliest_pages_are_capped() -> None:
    pages = tuple(
        PageTriage(document_id=f"p{k:02d}", label="keep", cost=k / 1000, low=0, high=0)
        for k in range(TOP_PAGES + 5)
    )
    payload = SegmentationTriagePayload(
        metric="cer", kept="GG", ideal="VV", threshold=0.02, confidence=0.95,
        pages=pages, strata=(StratumTriage(
            keep=len(pages), resegment=0, undetermined=0, unmeasured=0, clusters=1,
        ),),
    )  # fmt: skip
    from cinoc.reports.sections import segmentation

    html = segmentation._top(payload.pages, "fr")
    assert html.count("<tr>") == TOP_PAGES + 1  # en-tête compris
    assert "p14" in html and "p04" not in html


@pytest.mark.parametrize(("costs", "bars"), [((0.001, 0.035), 4), ((0.0, 5.0), 40)])
def test_the_histogram_has_one_bar_per_point_up_to_a_cap(
    costs: tuple[float, ...], bars: int
) -> None:
    pages = [PageTriage(document_id=str(c), label="keep", cost=c) for c in costs]
    assert _histogram(pages, "fr").count("<rect") == bars


def test_the_full_report_places_the_section(tmp_path: Path) -> None:
    html = default_report_renderer().render(_result(tmp_path, analyses=_ALL))
    assert 'id="r-segmentation"' in html


def test_the_costliest_pages_are_overlaid(tmp_path: Path) -> None:
    html = _render(tmp_path, analyses=_ALL)
    assert "Superpositions des pages les plus coûteuses" in html
    overlay = html.split('<figure class="seg-overlay">', 1)[1]
    # Un chemin par calque : la VT (deux lignes) et la chaîne gardée (une).
    assert overlay.count("<path") == 2
    assert 'd="M50 100h400v40h-400zM50 160h400v40h-400z"' in overlay
    assert "vérité terrain" in overlay and "<code>GG</code>" in overlay


def test_the_overlays_hold_a_byte_budget() -> None:
    """Le pire cas — six pages, trois calques pleins — reste sous 200 ko."""
    from cinoc.evaluation.overlays import MAX_BOXES, OVERLAY_PAGES
    from cinoc.evaluation.qc_payloads import OverlayLayer, PageOverlay
    from cinoc.reports.sections import segmentation

    boxes = tuple((100, 10 * k, 900, 10 * k + 8) for k in range(MAX_BOXES))
    page = PageOverlay(document_id="p", cost=0.1, label="resegment", layers=tuple(
        OverlayLayer(name=r, role=r, height=4000, boxes=boxes)  # type: ignore[arg-type]
        for r in ("truth", "kept", "resegmented")
    ))  # fmt: skip
    size = OVERLAY_PAGES * len(segmentation._overlay(page, None, "fr").encode())
    assert size < 200_000


def test_exports_beyond_the_budget_are_not_embedded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Q10 (D-331) : un export plus gros que le budget n'est pas embarqué en
    ``data:`` — le rapport renvoie à l'option de la CLI ; en deçà, rien ne change."""
    from cinoc.reports import renderer

    result = _result(tmp_path, analyses=_ALL)
    html = renderer.default_report_renderer().render(result)
    assert 'download="r.json" href="data:application/json' in html
    monkeypatch.setattr(renderer, "EMBEDDED_EXPORT_MAX", 100)
    html = renderer.default_report_renderer().render(result)
    assert "data:application/json" not in html and "data:text/csv" not in html
    assert "JSON : --json" in html and "CSV : --csv" in html
