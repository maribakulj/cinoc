"""La mise en page dessinée dans la fiche de chaque page (D-335) : un SVG sur
l'image, une sortie à la fois, trois lectures, la description logique ; et la
typologie des paires dans la section segmentation."""

from __future__ import annotations

from pathlib import Path

from cinoc.evaluation.qc_payloads import (
    LayoutLayerView,
    LayoutPageView,
    LayoutViewsPayload,
    OutlineGroup,
    TypeAgreement,
)
from cinoc.reports.section import SectionContext
from cinoc.reports.sections._layout_view import layout_block, type_agreement
from cinoc.reports.sections.document_detail import DocumentDetailSection
from cinoc.reports.sections.segmentation import SegmentationSection
from tests.reports.test_qc_tables import _result

_TRUTH = LayoutLayerView(
    name="truth",
    height=1500,
    boxes=((50, 50, 950, 150), (50, 200, 450, 700), (500, 200, 950, 700)),
    categories=("title", "main_text", "main_text"),
    excerpts=("JAURÈS ASSASSINÉ", "Jaurès est mort", "<b>"),
    outline=(OutlineGroup(ordered=True, members=(0, 1, 2)),),
    typed=True,
)
_DOCLING = LayoutLayerView(
    name="docling",
    height=1500,
    boxes=((55, 55, 945, 145), (50, 200, 950, 700)),
    categories=("title", "main_text"),
    status="af",
    pairs=(0, -1),
    truth_status="aff",
    outline=(0, 1),
    typed=True,
)
_TESS = LayoutLayerView(
    name="tesseract",
    height=1500,
    boxes=((50, 50, 950, 150),),
    categories=("untyped",),
    status="a",
    pairs=(0,),
    truth_status="amm",
    outline=(0,),
)
_PAGE = LayoutPageView(document_id="p1", layers=(_TRUTH, _DOCLING, _TESS))


def test_the_page_is_drawn_with_one_output_shown() -> None:
    html = layout_block(_PAGE, "page.jpg", "", "fr")
    assert '<svg class="dd-fac-img seg-svg" viewBox="0 0 1000 1500"' in html
    assert '<image href="page.jpg"' in html
    # le premier pipeline est montré, l'autre caché (sans JS aussi)
    assert '<g class="seg-out" data-for="docling">' in html
    assert '<g class="seg-out" data-for="tesseract" display="none">' in html
    # chaque région de la VT porte, pour chaque sortie, son statut
    assert html.count('class="s-f"') == 2 and html.count('class="s-m"') == 2
    for mode in ("errors", "types", "order"):
        assert f'data-seg-mode="{mode}"' in html


def test_types_articles_and_reading_order_are_labelled() -> None:
    html = layout_block(_PAGE, None, "", "fr")
    assert "<image" not in html
    assert 'class="c-title g0"' in html and "titre · A1" in html
    assert '<text x="53" y="64" class="seg-num">A1</text>' in html
    assert '<polyline points="500,100 250,450 725,450" class="seg-path g0"/>' in html
    # une sortie sans type ni article le dit
    assert "<code>tesseract</code> ne déclare aucun type de zone de texte" in html
    assert "<code>docling</code> ne déclare aucun article" in html


def test_the_logical_description_lists_both_sides() -> None:
    html = layout_block(_PAGE, None, "", "fr")
    outline = html.split('<details class="seg-outline">', 1)[1]
    assert "article A" in outline and "« JAURÈS ASSASSINÉ »" in outline
    assert "« ≈ JAURÈS ASSASSINÉ »" in outline  # le titre apparié de docling
    assert "fusionne plusieurs zones" in outline
    assert "&lt;b&gt;" in outline and "<b>»" not in outline


def test_a_page_root_is_unfolded_but_a_banner_group_stays() -> None:
    """La racine non ordonnée d'un PAGE (bandeau + articles) est dépliée ; le
    bandeau, groupe de zones seules, reste « sans ordre déclaré »."""
    truth = _TRUTH.model_copy(
        update={
            "outline": (
                OutlineGroup(
                    ordered=False,
                    members=(
                        OutlineGroup(ordered=False, members=(0,)),
                        OutlineGroup(ordered=True, members=(1, 2)),
                    ),
                ),
            )
        }
    )
    html = layout_block(_PAGE.model_copy(update={"layers": (truth,)}), None, "", "fr")
    outline = html.split('<ol class="seg-ol">', 1)[1]
    assert outline.startswith('<li><span class="seg-art">sans ordre déclaré</span><ul>')
    assert outline.count("sans ordre déclaré") == 1 and "article A" in outline


def test_type_agreement_counts_same_types_and_confusions() -> None:
    payload = LayoutViewsPayload(
        types=(
            TypeAgreement(
                pipeline="docling", truth="main_text", output="main_text", count=8
            ),
            TypeAgreement(
                pipeline="docling", truth="title", output="main_text", count=2
            ),
            TypeAgreement(
                pipeline="tesseract", truth="title", output="untyped", count=5
            ),
        )
    )
    html = type_agreement(payload, "fr")
    assert "<td>10</td><td>8 (80,0 %)</td><td>titre → texte principal (2)</td>" in html
    assert "<td>5</td><td>aucun type de zone de texte</td>" in html


def test_a_real_run_draws_its_page_in_the_document_panel(tmp_path: Path) -> None:
    result = _result(tmp_path, triage=False, analyses=("layout_views",))
    ctx = SectionContext(lang="fr")  # type: ignore[call-arg]
    detail = DocumentDetailSection().render(result, ctx)
    assert detail is not None
    assert "seg-svg" in detail and 'data-seg-engine="GG"' in detail
    assert "Description logique" in detail
    section = SegmentationSection().render(result, ctx)
    assert section is not None and "Typologie des zones appariées" in section


def test_without_the_analysis_the_panel_keeps_its_facsimile(tmp_path: Path) -> None:
    result = _result(tmp_path, triage=False, analyses=("region_types",))
    detail = DocumentDetailSection().render(result, SectionContext(lang="fr"))  # type: ignore[call-arg]
    assert detail is not None and "seg-svg" not in detail
