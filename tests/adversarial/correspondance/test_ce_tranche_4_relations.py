"""Tranche 4 · fusions et scissions, hors bijection (§ 2.4 c, P18).

« Ce sont des relations distinctes de la bijection, calculées sur les matrices
IoGT et IoDT avec le seuil θ_m. Elles sont publiées comme comptes et ne
modifient pas tp/fp/fn. Une région de VT qui en recouvre une autre rend ses
relations ``not_applicable`` (``ref_overlap``), et ce nombre est publié. La
justification par Kirillov et al. est retirée. »

**Question remontée** (voir le rapport) : le contrat ne nomme ni le champ ni la
métrique qui publient ces comptes, ni le nombre qu'« ``ref_overlap`` … est
publié » désigne. Ces tests lisent donc ce que le contrat fixe (le motif
``ref_overlap``, la conservation de tp/fp/fn) et ne supposent aucun nom de
champ : ils cherchent le motif dans la sérialisation du ``RunResult``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.domain.layout import CanonicalLayout, LayoutPage
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.correspondance._correspondance import (
    brique_layout,
    chaine_independante,
    detection,
    mise_en_page_json,
    monter,
    publie,
    region,
    une_page,
)

pytestmark = pytest.mark.tranche("4")

BANDES = [
    ("r1", (0, 0, 30, 10), "a"),
    ("r2", (30, 0, 60, 10), "b"),
    ("r3", (60, 0, 90, 10), "c"),
]
LARGE = [("h", (0, 0, 90, 10), "abc")]


def test_p18__une_fusion_ne_change_pas_tp_fp_fn() -> None:
    """Une région d'hypothèse **couvre** trois régions de la VT : IoGT de chacune
    = 1 ≥ θ_m — une fusion. Mais l'IoU de chaque paire est 1/3 < 1/2 : aucune
    paire admissible, donc ``tp = 0``, ``fp = 1`` (la grande région), ``fn = 3``.
    La relation de fusion, publiée à part, ne transforme pas ces comptes (garde :
    vert avant et après la tranche)."""
    assert detection(une_page(BANDES, 90, 10), une_page(LARGE, 90, 10)) == (0, 1, 3)


def test_p18__une_scission_ne_change_pas_tp_fp_fn() -> None:
    """Symétrique : trois régions d'hypothèse **découpent** une région de VT (IoDT
    de chacune = 1 ≥ θ_m — une scission) ; aucune paire admissible (IoU 1/3) :
    ``tp = 0``, ``fp = 3``, ``fn = 1`` (garde : vert avant et après)."""
    assert detection(une_page(LARGE, 90, 10), une_page(BANDES, 90, 10)) == (0, 3, 1)


def _mesurer(tmp_path: Path, verite: CanonicalLayout) -> object:
    """Un run dont la VT est ``verite`` et dont l'hypothèse est la même mise en
    page (segmenteur indépendant : pas de filiation)."""
    brique = brique_layout(
        "ce_copie", lambda _appel: mise_en_page_json(verite), entree=T.IMAGE
    )
    campagne = monter(
        tmp_path,
        verite=mise_en_page_json(verite),
        pipeline_=chaine_independante(brique),
        briques=[brique],
        metriques=("region_detection",),
        nom_vt="d1.gt.json",
    )
    return campagne.resultat


def _layout(
    regions: list[tuple[str, tuple[int, int, int, int], str]],
) -> CanonicalLayout:
    return CanonicalLayout(
        pages=(
            LayoutPage(
                width=100,
                height=100,
                regions=tuple(region(i, b, t) for i, b, t in regions),
                reading_order=tuple(i for i, _, _ in regions),
            ),
        )
    )


def test_p18__une_region_de_vt_qui_en_recouvre_une_autre_est_signalee_ref_overlap(
    tmp_path: Path,
) -> None:
    """PAGE autorise l'imbrication : r2 est **dans** r1. Les relations de fusion
    et de scission d'une telle VT ne sont pas définies (une région de VT qui en
    recouvre une autre) : elles sont ``not_applicable``, motif ``ref_overlap``,
    et le signalement est publié dans le ``RunResult``."""
    resultat = _mesurer(
        tmp_path / "recouvre",
        _layout(
            [("r1", (0, 0, 100, 100), "AAAA BBBB"), ("r2", (0, 0, 100, 60), "AAAA")]
        ),
    )
    assert publie("ref_overlap", resultat), (
        "le motif `ref_overlap` n'est publié nulle part dans le RunResult"
    )


def test_p18__une_vt_sans_recouvrement_ne_porte_pas_ref_overlap(tmp_path: Path) -> None:
    """Contrôle : une VT dont les régions sont disjointes n'est pas signalée
    (le signalement n'est pas systématique)."""
    resultat = _mesurer(
        tmp_path / "disjoint",
        _layout([("r1", (0, 0, 100, 40), "AAAA"), ("r2", (0, 60, 100, 100), "BBBB")]),
    )
    assert not publie("ref_overlap", resultat)
