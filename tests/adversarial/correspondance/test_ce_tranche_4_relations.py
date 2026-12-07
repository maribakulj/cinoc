"""Tranche 4 · fusions et scissions, hors bijection (§ 2.4 c et d, P18).

§ 2.4 d : des métriques de famille ``proportion`` (dénominateur de référence),
dans la vue de structure, qui ne touchent ni tp, ni fp, ni fn de
``region_detection`` :

- ``region_ref_overlap`` : k = régions feuilles de VT dont la moitié au moins de
  la plus petite est dans une autre (2·|a ∩ b| ≥ min(|a|, |b|), D-336) ; n =
  régions feuilles de VT ;
- ``region_merge_rate`` : k = régions de VT non ``ref_overlap`` couvertes par une
  région d'hypothèse qui couvre au moins deux telles régions, avec
  2·|g ∩ d| ≥ |g| (IoGT ≥ θ_m = 1/2, inclusif, exact), hors fusions
  **admissibles** (D-337) ; n = régions de VT non ``ref_overlap`` ;
- ``region_split_rate`` : k = régions de VT non ``ref_overlap`` couvertes par au
  moins deux régions d'hypothèse avec 2·|g ∩ d| ≥ |d| (IoDT ≥ θ_m), hors
  scissions admissibles ; n = idem ;
- ``region_merge_allowable_rate``, ``region_split_allowable_rate`` : les
  admissibles — régions qui se suivent directement dans un même groupe ordonné et
  empilées ; morceaux empilés deux à deux (D-337).

L'oracle (``_correspondance.relations_attendues``) applique ces définitions
littéralement, en ``Fraction``, page par page, aux régions **feuilles**.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from cinoc.domain.layout import CanonicalLayout
from tests.adversarial._hypothese import DETERMINISTE
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.correspondance._correspondance import (
    RELATIONS,
    Boite,
    attendu_page,
    brique_layout,
    chaine_independante,
    detection,
    exiger_metrique,
    mise_en_page,
    mise_en_page_json,
    monter,
    page,
    region,
    relations_attendues,
    relations_observees,
    relative,
    une_page,
)

pytestmark = pytest.mark.tranche("4")

PROFIL = settings(DETERMINISTE, max_examples=400)

BANDES = [
    ("r1", (0, 0, 30, 10), "a"),
    ("r2", (30, 0, 60, 10), "b"),
    ("r3", (60, 0, 90, 10), "c"),
]
LARGE = [("h", (0, 0, 90, 10), "abc")]


def test_p18__une_fusion_ne_change_pas_tp_fp_fn() -> None:
    """Une région d'hypothèse **couvre** trois régions de la VT : IoGT de chacune
    = 1 ≥ θ_m — une fusion. Mais l'IoU de chaque paire est 1/3 < 1/2 : aucune
    paire admissible, donc ``tp = 0``, ``fp = 1`` (la grande région), ``fn = 3``
    (garde : vert avant et après la tranche)."""
    assert detection(une_page(BANDES, 90, 10), une_page(LARGE, 90, 10)) == (0, 1, 3)


def test_p18__une_scission_ne_change_pas_tp_fp_fn() -> None:
    """Symétrique : trois régions d'hypothèse **découpent** une région de VT (IoDT
    de chacune = 1 ≥ θ_m — une scission) ; aucune paire admissible (IoU 1/3) :
    ``tp = 0``, ``fp = 3``, ``fn = 1`` (garde : vert avant et après)."""
    assert detection(une_page(LARGE, 90, 10), une_page(BANDES, 90, 10)) == (0, 3, 1)


def test_p18__une_fusion_est_comptee_par_region_merge_rate() -> None:
    """Les trois bandes de la VT sont toutes couvertes par la grande région de
    l'hypothèse (IoGT = 1, au moins deux couvertes) : fusion, k = 3 sur n = 3.
    Aucune scission (aucune région de VT n'est couverte par deux régions
    d'hypothèse) ; aucun recouvrement dans la VT."""
    ref, hyp = une_page(BANDES, 90, 10), une_page(LARGE, 90, 10)
    assert relations_observees(ref, hyp) == {
        "region_ref_overlap": (0, 3),
        "region_merge_rate": (3, 3),
        "region_split_rate": (0, 3),
        "region_merge_allowable_rate": (0, 3),
        "region_split_allowable_rate": (0, 3),
    }


def test_p18__une_scission_est_comptee_par_region_split_rate() -> None:
    """La grande région de la VT est découpée par trois régions d'hypothèse
    (IoDT = 1 pour chacune) : scission, k = 1 sur n = 1."""
    ref, hyp = une_page(LARGE, 90, 10), une_page(BANDES, 90, 10)
    assert relations_observees(ref, hyp) == {
        "region_ref_overlap": (0, 1),
        "region_merge_rate": (0, 1),
        "region_split_rate": (1, 1),
        "region_merge_allowable_rate": (0, 1),
        "region_split_allowable_rate": (0, 1),
    }


def test_p18__une_vt_emboitee_est_ref_overlap_et_sort_des_relations() -> None:
    """PAGE autorise l'imbrication : r2 est **dans** r1. Les deux régions de VT
    en recouvrent une autre : ``region_ref_overlap`` = 2 sur 2, et les relations
    de fusion et de scission n'ont plus aucune région sur laquelle porter
    (n = 0)."""
    ref = une_page(
        [("r1", (0, 0, 100, 100), "AAAA BBBB"), ("r2", (0, 0, 100, 60), "AAAA")]
    )
    hyp = une_page([("h", (0, 0, 100, 100), "x")])
    assert relations_observees(ref, hyp) == {
        "region_ref_overlap": (2, 2),
        "region_merge_rate": (0, 0),
        "region_split_rate": (0, 0),
        "region_merge_allowable_rate": (0, 0),
        "region_split_allowable_rate": (0, 0),
    }


def test_p18__des_regions_qui_se_touchent_ne_se_recouvrent_pas() -> None:
    """Aire d'intersection **> 0** : deux bandes contiguës (bord commun, aire
    nulle) ne sont pas ``ref_overlap``."""
    ref = une_page(BANDES[:2], 90, 10)
    assert relations_observees(ref, ref)["region_ref_overlap"] == (0, 2)


@st.composite
def pages_de_boites(draw: st.DrawFn) -> list[Boite]:
    boites = []
    for _ in range(draw(st.integers(1, 4))):
        x0, y0 = draw(st.integers(0, 12)), draw(st.integers(0, 12))
        boites.append(
            (
                x0,
                y0,
                min(20, x0 + draw(st.integers(2, 12))),
                min(20, y0 + draw(st.integers(2, 12))),
            )
        )
    return boites


@PROFIL
@given(ref=pages_de_boites(), hyp=pages_de_boites())
def test_p18__les_trois_metriques_egalent_l_oracle_enumeratif(ref, hyp) -> None:  # type: ignore[no-untyped-def]
    """§ 2.4 d : ``(k, n)`` des trois métriques = leurs définitions appliquées
    littéralement (``Fraction``, énumération de toutes les régions), sur de petites
    pages où les recouvrements, les fusions et les scissions abondent."""
    attendu = relations_attendues(
        [relative(b, 20, 20) for b in ref], [relative(b, 20, 20) for b in hyp]
    )
    mep_ref = une_page([(f"r{i}", b, None) for i, b in enumerate(ref)], 20, 20)
    mep_hyp = une_page([(f"h{j}", b, None) for j, b in enumerate(hyp)], 20, 20)
    assert relations_observees(mep_ref, mep_hyp) == attendu, f"ref={ref}, hyp={hyp}"


@st.composite
def colonnes_et_ordre(draw: st.DrawFn) -> tuple[list[Boite], list[Boite], list[int]]:
    """Des paragraphes empilés en deux colonnes, un ordre de lecture tiré parmi
    toutes leurs permutations, et des régions d'hypothèse qui en réunissent ou en
    découpent : de quoi faire abonder les fusions admissibles ou non."""
    ref = [(x, y, x + 8, y + 4) for x in (0, 10) for y in (0, 5, 10, 15)]
    ref = draw(st.lists(st.sampled_from(ref), min_size=1, max_size=5, unique=True))
    ordre = draw(st.permutations(list(range(len(ref)))))
    hyp = []
    for _ in range(draw(st.integers(1, 3))):
        x0, y0 = draw(st.sampled_from((0, 4, 10))), draw(st.sampled_from((0, 2, 5)))
        hyp.append(
            (
                x0,
                y0,
                min(20, x0 + draw(st.sampled_from((4, 8, 18)))),
                min(20, y0 + draw(st.sampled_from((4, 9, 15, 20)))),
            )
        )
    return ref, hyp, list(ordre)


@PROFIL
@given(cas=colonnes_et_ordre())
def test_d337__l_admissibilite_suit_l_ordre_declare(cas) -> None:  # type: ignore[no-untyped-def]
    """D-337 : une fusion n'est admissible que si les régions réunies se suivent
    directement dans l'ordre **déclaré** — une permutation quelconque, jamais
    l'ordre du fichier — et sont empilées ; l'oracle cherche cet ordre par
    énumération de toutes les permutations."""
    ref, hyp, ordre = cas
    attendu = relations_attendues(
        [relative(b, 20, 20) for b in ref], [relative(b, 20, 20) for b in hyp], ordre
    )
    mep_ref = une_page(
        [(f"r{i}", b, None) for i, b in enumerate(ref)],
        20,
        20,
        tuple(f"r{i}" for i in ordre),
    )
    mep_hyp = une_page([(f"h{j}", b, None) for j, b in enumerate(hyp)], 20, 20)
    assert relations_observees(mep_ref, mep_hyp) == attendu, f"{ref=}, {hyp=}, {ordre=}"


@PROFIL
@given(ref=pages_de_boites(), hyp=pages_de_boites())
def test_p18__les_relations_ne_changent_ni_tp_ni_fp_ni_fn(ref, hyp) -> None:  # type: ignore[no-untyped-def]
    """§ 2.4 c : les relations sont **hors bijection** et ne modifient pas
    tp/fp/fn. ``region_detection`` égale l'optimum de la bijection (énumération
    exhaustive, indépendante), quelles que soient les fusions, scissions et
    recouvrements que les trois métriques comptent sur la même instance."""
    exiger_metrique(*RELATIONS)
    elements_ref = [(f"r{i}", b, None) for i, b in enumerate(ref)]
    elements_hyp = [(f"h{j}", b, None) for j, b in enumerate(hyp)]
    attendu, _, _ = attendu_page(elements_ref, elements_hyp, 20, 20)
    assert (
        detection(une_page(elements_ref, 20, 20), une_page(elements_hyp, 20, 20))
        == attendu
    )


def test_p18__le_calcul_se_fait_page_par_page() -> None:
    """Deux pages : la page 1 a trois bandes de VT et une région d'hypothèse qui
    les couvre (fusion) ; la page 2 une région de VT et trois bandes d'hypothèse
    (scission). Les comptes s'additionnent page par page : fusion 3 sur 4 régions
    de VT, scission 1 sur 4 — pas de relation entre régions de pages
    différentes, même aux mêmes coordonnées."""
    haut = (0, 0, 90, 10)
    bandes = [(0, 0, 30, 10), (30, 0, 60, 10), (60, 0, 90, 10)]
    ref = mise_en_page(
        page([region(f"p1_{i}", b, None) for i, b in enumerate(bandes)], 90, 10),
        page([region("p2_0", haut, None)], 90, 10),
    )
    hyp = mise_en_page(
        page([region("h1", haut, None)], 90, 10),
        page([region(f"h2_{i}", b, None) for i, b in enumerate(bandes)], 90, 10),
    )
    p1 = relations_attendues(
        [relative(b, 90, 10) for b in bandes], [relative(haut, 90, 10)]
    )
    p2 = relations_attendues(
        [relative(haut, 90, 10)], [relative(b, 90, 10) for b in bandes]
    )
    somme = {
        nom: (p1[nom][0] + p2[nom][0], p1[nom][1] + p2[nom][1]) for nom in RELATIONS
    }
    assert somme["region_merge_rate"] == (3, 4) and somme["region_split_rate"] == (1, 4)
    assert relations_observees(ref, hyp) == somme


def _mesurer(tmp_path: Path, verite: CanonicalLayout) -> dict[str, tuple[int, int]]:
    """Un run dont la VT est ``verite`` et dont l'hypothèse est la même mise en
    page (segmenteur indépendant : pas de filiation) ; les trois métriques sont
    lues dans le ``RunResult``."""
    exiger_metrique(*RELATIONS)
    brique = brique_layout(
        "ce_copie", lambda _appel: mise_en_page_json(verite), entree=T.IMAGE
    )
    campagne = monter(
        tmp_path,
        verite=mise_en_page_json(verite),
        pipeline_=chaine_independante(brique),
        briques=[brique],
        metriques=("region_detection", *RELATIONS),
        nom_vt="d1.gt.json",
    )
    sortie = {}
    for nom in RELATIONS:
        score = campagne.score(nom)
        assert score.stat is not None, score.model_dump_json()
        sortie[nom] = (score.stat.count, score.stat.total)  # type: ignore[union-attr]
    return sortie


def test_p18__les_relations_sont_publiees_comme_comptes_dans_le_run_result(
    tmp_path: Path,
) -> None:
    """§ 2.4 c : « publiées comme comptes » — le ``RunResult`` d'un run complet
    porte, par document, les trois comptes (k, n) de la VT emboîtée : ``ref_overlap``
    2 sur 2 ; et, pour une VT sans recouvrement, 0 sur 2."""
    emboitee = CanonicalLayout(
        pages=(
            page(
                [
                    region("r1", (0, 0, 100, 100), "AAAA BBBB"),
                    region("r2", (0, 0, 100, 60), "AAAA"),
                ]
            ),
        )
    )
    disjointe = CanonicalLayout(
        pages=(
            page(
                [
                    region("r1", (0, 0, 100, 40), "AAAA"),
                    region("r2", (0, 60, 100, 100), "BBBB"),
                ]
            ),
        )
    )
    assert _mesurer(tmp_path / "emboitee", emboitee)["region_ref_overlap"] == (2, 2)
    assert _mesurer(tmp_path / "disjointe", disjointe)["region_ref_overlap"] == (0, 2)
