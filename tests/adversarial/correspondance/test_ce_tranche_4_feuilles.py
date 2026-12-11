"""Tranche 4 · un seul ensemble d'appariement : les régions feuilles (§ 2.4 d).

« L'appariement (détection, ``region_cer``, relations) porte sur les régions
**feuilles** (``leaf_regions()``) : un seul ensemble pour toutes, conformément à
l'appariement unique. Un bloc composé n'est pas une unité d'appariement en
1.0. »

Cas : un bloc composé C (ALTO ``ComposedBlock``, PAGE région imbriquée) dont la
boîte est celle de ses trois feuilles côte à côte ; l'hypothèse n'a qu'une
région pleine largeur. Si C était une unité, elle s'apparierait avec la région
d'hypothèse (IoU 1) ; sur les feuilles, aucune paire n'est admissible (IoU 1/3).
"""

from __future__ import annotations

import pytest

from cinoc.domain.layout import CanonicalLayout
from tests.adversarial.correspondance._correspondance import (
    RELATIONS,
    detection,
    erreurs_region_cer,
    exiger_metrique,
    mise_en_page,
    page,
    region,
    relations_observees,
)

pytestmark = pytest.mark.tranche("4")

BANDES = [
    ("r1", (0, 0, 30, 10), "a"),
    ("r2", (30, 0, 60, 10), "b"),
    ("r3", (60, 0, 90, 10), "c"),
]
LARGE = (0, 0, 90, 10)


def _compose() -> CanonicalLayout:
    bloc = region("C", LARGE).model_copy(
        update={"regions": tuple(region(i, b, t) for i, b, t in BANDES)}
    )
    return mise_en_page(page([bloc], 90, 10))


def _plat() -> CanonicalLayout:
    return mise_en_page(page([region(i, b, t) for i, b, t in BANDES], 90, 10))


def _large() -> CanonicalLayout:
    return mise_en_page(page([region("H", LARGE, "abc")], 90, 10))


def test_feuilles__un_bloc_compose_n_est_pas_une_unite_d_appariement() -> None:
    """Détection et ``region_cer`` : le bloc composé C de la VT n'apparie pas la
    région d'hypothèse pleine largeur. Détection sur les trois feuilles :
    tp = 0, fp = 1, fn = 3 ; ``region_cer`` : aucune paire, 3 caractères de VT en
    suppressions et 3 d'hypothèse en insertions : 6 sur 3."""
    assert detection(_compose(), _large()) == (0, 1, 3)
    assert erreurs_region_cer(_compose(), _large()) == (6, 3)


def test_feuilles__symetrique_cote_hypothese() -> None:
    """Même règle pour une hypothèse composée : (0, 3, 1) contre une VT pleine
    largeur ; ``region_cer`` 6 sur 3."""
    vt = _large()
    assert detection(vt, _compose()) == (0, 3, 1)
    assert erreurs_region_cer(vt, _compose()) == (6, 3)


def test_feuilles__les_relations_voient_les_memes_feuilles() -> None:
    """Les relations portent sur le même ensemble : le bloc composé n'est pas une
    région de VT (n = 3 feuilles, pas 4), ne recouvre pas ses feuilles
    (``ref_overlap`` 0) et la région d'hypothèse pleine largeur les fusionne."""
    exiger_metrique(*RELATIONS)
    assert relations_observees(_compose(), _large()) == {
        "region_ref_overlap": (0, 3),
        "region_merge_rate": (3, 3),
        "region_split_rate": (0, 3),
        "region_merge_allowable_rate": (0, 3),
        "region_split_allowable_rate": (0, 3),
    }


def test_feuilles__un_bloc_compose_equivaut_a_ses_feuilles_a_plat() -> None:
    """Un seul ensemble : composer ou non les mêmes feuilles ne change **aucun** des
    comptes, côté VT comme côté hypothèse."""
    for ref, hyp in ((_compose(), _large()), (_plat(), _large())):
        assert detection(ref, hyp) == (0, 1, 3)
        assert erreurs_region_cer(ref, hyp) == (6, 3)
    assert detection(_compose(), _plat()) == detection(_plat(), _plat()) == (3, 0, 0)
    assert erreurs_region_cer(_compose(), _plat()) == (0, 3)
