"""Les événements de structure d'une page, définis une fois (D-414) : chacun
sur un cas construit, et aucune autre définition dans le code."""

from __future__ import annotations

import re
from pathlib import Path

from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    Region,
)
from cinoc.evaluation.line_matching import match_lines
from cinoc.evaluation.structure_events import line_events

ROOT = Path(__file__).resolve().parents[2] / "cinoc"


def _line(x: int, y: int, w: int, text: str = "abcdefghij") -> Line:
    return Line(text=text, geometry=Geometry(bbox=BBox(x=x, y=y, width=w, height=40)))


def _layout(*regions: Region) -> CanonicalLayout:
    return CanonicalLayout(
        pages=(LayoutPage(width=1000, height=1500, regions=regions),)
    )


def _events(reference: CanonicalLayout, hypothesis: CanonicalLayout):  # type: ignore[no-untyped-def]
    (page,) = match_lines(reference, hypothesis)
    return line_events(page)


def test_each_event_on_a_built_page() -> None:
    """Deux colonnes de la VT (régions ``g`` et ``d``), trois lignes chacune.

    La sortie : la ligne 0 de gauche coupée en deux ; les lignes 1 des deux
    colonnes lues en une ligne qui traverse ; la ligne 2 de gauche et la ligne 0
    de droite manquées ; une ligne parasite en bas de page ; la ligne 2 de
    droite juste."""
    gauche = Region(id="g", lines=tuple(_line(50, 100 + 60 * k, 400) for k in range(3)))
    droite = Region(
        id="d", lines=tuple(_line(550, 100 + 60 * k, 400) for k in range(3))
    )
    sortie = Region(
        id="s",
        lines=(
            _line(50, 100, 200),
            _line(250, 100, 200),
            _line(50, 160, 900),
            _line(550, 220, 400),
            _line(50, 1300, 400),
        ),
    )
    events = _events(_layout(gauche, droite), _layout(sortie))
    # Indices de la VT dans l'ordre de la page : g0 g1 g2 d0 d1 d2.
    assert events.split == {0}
    assert events.merged == {1, 4}
    assert events.crossing == {2}
    assert events.crossed == {1, 4}
    assert events.missed == {2, 3}
    assert events.spurious == {4}
    assert events.misplaced == 0


def test_lines_read_out_of_order_are_misplaced() -> None:
    lignes = tuple(_line(50, 100 + 60 * k, 800) for k in range(4))
    melangees = (lignes[2], lignes[0], lignes[1], lignes[3])
    events = _events(
        _layout(Region(id="b", lines=lignes)), _layout(Region(id="s", lines=melangees))
    )
    assert events.misplaced == 1
    assert not (events.split or events.merged or events.missed or events.spurious)


def test_no_other_module_reads_the_candidates_to_define_an_event() -> None:
    """Une seule définition : hors de l'appariement et des événements, aucun
    module ne relit les paires candidates pour compter une coupure, une fusion,
    une ligne manquée ou traversante."""
    reads = re.compile(r"\.(hyps_of|refs_of)\(|\.admissible\b")
    allowed = {"evaluation/line_matching.py", "evaluation/structure_events.py"}
    offenders = [
        path.relative_to(ROOT).as_posix()
        for path in ROOT.rglob("*.py")
        if path.relative_to(ROOT).as_posix() not in allowed
        and reads.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []
