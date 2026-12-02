"""Quatre défauts de lecture trouvés sur une vérité terrain réelle (D-314).

Corpus : « OCR corrigé de documents de presse » de la BnF (api.bnf.fr), PAGE
2010/2013 et ALTO Gallica FineReader. Chaque cas reproduit, en miniature, la
forme exacte du fichier qui a fait défaut :

1. un PAGE dont le texte n'est porté **que par la région** (``TextEquiv`` de
   ``TextRegion``, aucune ``TextLine`` — format IMPACT / Europeana Newspapers) :
   la vérité terrain était déclarée « sans texte exploitable » ;
2. une vérité terrain XML précédée d'un **BOM UTF-8** : lue comme du JSON,
   déclarée illisible ;
3. un ``BASELINE`` ALTO **numérique** (ALTO ≤ 4.1 : une ordonnée, pas une
   polyligne) : « illisible, géométrie ignorée », une fois par ligne ;
4. des lignes de région rangées **hors de l'ordre vertical** dans le fichier :
   le texte suit l'ordre du fichier, sans que rien ne le signale.
"""

from __future__ import annotations

import logging

import pytest

from cinoc.domain.artifacts import ArtifactType
from cinoc.evaluation.representations import load_representation
from cinoc.formats.alto.parser import parse_alto
from cinoc.formats.layout_text import layout_text
from cinoc.formats.layout_xml import parse_layout_xml

_PAGE_2010 = "http://schema.primaresearch.org/PAGE/gts/pagecontent/2010-03-19"


def _page_xml(body: str, ns: str = _PAGE_2010) -> bytes:
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<PcGts xmlns="{ns}">'
        f'<Page imageFilename="p.tif" imageWidth="1000" imageHeight="1000">'
        f"{body}</Page></PcGts>"
    ).encode()


_REGION_TEXT_ONLY = _page_xml(
    '<TextRegion id="r1"><Coords points="10,10 500,10 500,200 10,200"/>'
    "<TextEquiv><Unicode>Le Journal ne paraîtra pas\ndemain, jour de fête.</Unicode>"
    "</TextEquiv></TextRegion>"
    '<TextRegion id="r2"><Coords points="10,300 500,300 500,400 10,400"/>'
    "<TextEquiv><Unicode>THÉÂTRE</Unicode></TextEquiv></TextRegion>"
)


def test_region_level_text_becomes_lines() -> None:
    """Le texte d'une région sans ligne n'est plus perdu : une ligne par ligne
    du ``TextEquiv``, sans géométrie (le fichier n'en donne pas)."""
    layout = parse_layout_xml(_REGION_TEXT_ONLY)
    assert layout_text(layout) == (
        "Le Journal ne paraîtra pas\ndemain, jour de fête.\nTHÉÂTRE"
    )
    regions = layout.pages[0].regions
    assert [len(r.lines) for r in regions] == [2, 1]
    assert all(line.geometry is None for r in regions for line in r.lines)
    # La géométrie de la région, elle, est gardée : la région reste localisable.
    assert regions[0].geometry is not None


def test_line_text_still_wins_over_region_text() -> None:
    """Quand la région a des lignes, ce sont elles qui font foi — le
    ``TextEquiv`` de région n'est qu'un repli (pas un doublon)."""
    xml = _page_xml(
        '<TextRegion id="r1"><Coords points="0,0 10,0 10,10"/>'
        '<TextLine id="l1"><Coords points="0,0 10,0 10,5"/>'
        "<TextEquiv><Unicode>ligne</Unicode></TextEquiv></TextLine>"
        "<TextEquiv><Unicode>texte de région</Unicode></TextEquiv></TextRegion>"
    )
    assert layout_text(parse_layout_xml(xml)) == "ligne"


def test_bom_prefixed_xml_truth_loads(tmp_path) -> None:  # noqa: ANN001
    """Un BOM UTF-8 en tête ne fait plus prendre le XML pour du JSON."""
    path = tmp_path / "gt.xml"
    path.write_bytes(b"\xef\xbb\xbf" + _REGION_TEXT_ONLY)
    layout = load_representation(str(path), ArtifactType.LAYOUT)
    assert layout_text(layout).startswith("Le Journal")


def _alto(baseline: str) -> bytes:
    return (
        '<alto xmlns="http://www.loc.gov/standards/alto/ns-v2#"><Layout>'
        '<Page ID="P1" WIDTH="1000" HEIGHT="1000"><PrintSpace>'
        '<TextBlock ID="b1" HPOS="10" VPOS="10" WIDTH="500" HEIGHT="100">'
        '<TextLine ID="l1" HPOS="12" VPOS="40" WIDTH="300" HEIGHT="30" '
        f'BASELINE="{baseline}">'
        '<String CONTENT="Bonjour" HPOS="12" VPOS="40" WIDTH="100" HEIGHT="30"/>'
        "</TextLine></TextBlock></PrintSpace></Page></Layout></alto>"
    ).encode()


def test_numeric_alto_baseline_is_a_horizontal_line(caplog) -> None:  # noqa: ANN001
    """ALTO ≤ 4.1 : ``BASELINE`` est une ordonnée. Elle devient la ligne de base
    horizontale de la ligne (de HPOS à HPOS + WIDTH), sans avertissement."""
    with caplog.at_level(logging.WARNING):
        doc = parse_alto(_alto("62"))
    line = doc.pages[0].blocks[0].lines[0]
    assert line.baseline == ((12, 62), (312, 62))
    assert "BASELINE" not in caplog.text


def test_numeric_baseline_decimal_and_polyline_still_parse() -> None:
    assert parse_alto(_alto("62.6")).pages[0].blocks[0].lines[0].baseline == (
        (12, 63),
        (312, 63),
    )
    poly = parse_alto(_alto("12,60 312,64")).pages[0].blocks[0].lines[0].baseline
    assert poly == ((12, 60), (312, 64))


def _region_with_lines(*tops: int) -> bytes:
    lines = "".join(
        f'<TextLine id="l{i}">'
        f'<Coords points="10,{y} 400,{y} 400,{y + 20} 10,{y + 20}"/>'
        f"<TextEquiv><Unicode>ligne {i}</Unicode></TextEquiv></TextLine>"
        for i, y in enumerate(tops, 1)
    )
    return _page_xml(
        '<TextRegion id="r1"><Coords points="0,0 500,0 500,500 0,500"/>'
        f"{lines}</TextRegion>"
    )


def test_lines_out_of_vertical_order_are_reported(caplog) -> None:  # noqa: ANN001
    """Les lignes gardent l'ordre du fichier (aucune réinterprétation), mais
    une région dont les lignes remontent est signalée, une fois par page."""
    with caplog.at_level(logging.WARNING):
        layout = parse_layout_xml(_region_with_lines(100, 40, 160))
    assert layout_text(layout) == "ligne 1\nligne 2\nligne 3"
    assert "hors de l'ordre vertical" in caplog.text
    assert caplog.text.count("hors de l'ordre vertical") == 1


def test_lines_in_vertical_order_are_silent(caplog) -> None:  # noqa: ANN001
    with caplog.at_level(logging.WARNING):
        parse_layout_xml(_region_with_lines(40, 100, 160))
    assert "hors de l'ordre vertical" not in caplog.text


@pytest.mark.parametrize("tops", [(40, 45, 100), (40, 100, 100)])
def test_overlapping_or_equal_lines_are_not_an_inversion(tops, caplog) -> None:  # noqa: ANN001
    """Seule une ligne **entièrement au-dessus** de la précédente compte."""
    with caplog.at_level(logging.WARNING):
        parse_layout_xml(_region_with_lines(*tops))
    assert "hors de l'ordre vertical" not in caplog.text
