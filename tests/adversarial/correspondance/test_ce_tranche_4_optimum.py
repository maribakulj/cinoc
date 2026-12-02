"""Tranche 4 · M8 sans filiation : l'appariement est l'optimum lexicographique.

``CONTRATS.md`` § 2.4 a, étape 2 (« Aucun identifiant n'intervient à l'étape 2.
Sans filiation, l'appariement entier est l'optimum de l'énumération
exhaustive »), M8 (§ 3), M4 pour le numérateur.

Le critère lexicographique : (1) nombre de paires **admissibles**
(``2·|∩| ≥ |∪|``, O2, en arithmétique exacte), (2) Σ IoU, (3) Σ distance
d'édition des textes appariés, (4) ordre géométrique canonique. Les tests
l'énumèrent **tout entier** (``_correspondance.tous_les_couplages``, sur de
petites instances) et comparent à ce que publient ``region_detection`` et
``region_cer`` ; ``scipy.optimize.linear_sum_assignment`` est le second oracle
sur les instances sans ex æquo. Aucun de ces oracles n'appelle Cinoc.

Rouge aujourd'hui pour trois raisons que les tests séparent : la
correspondance « id d'abord » (``layout.correspondance``) apparie par nom dès
qu'un id est partagé ; le glouton (``_greedy_pairs``) n'est pas l'optimum ; l'IoU
est relative et flottante (``x / width``), donc l'admissibilité dépend de la
largeur de la page (``k5_seuil_iou_flottant.py``).
"""

from __future__ import annotations

from fractions import Fraction

import numpy as np
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st
from scipy.optimize import linear_sum_assignment

from tests.adversarial._hypothese import DETERMINISTE
from tests.adversarial.correspondance._correspondance import (
    Boite,
    Item,
    admissible,
    attendu_page,
    detection,
    erreurs_possibles,
    erreurs_region_cer,
    iou,
    items,
    mise_en_page,
    page,
    region,
    relative,
    tous_les_couplages,
    une_page,
)

pytestmark = pytest.mark.tranche("4")

#: Les erreurs du glouton sont rares sur de petites instances : 500 exemples (graine
#: fixée, donc rejouables) les trouvent tous.
PROFIL = settings(DETERMINISTE, max_examples=500)

COTE = 20
POOL_IDS = ("r0", "r1", "r2", "r3", "h0", "h1", "h2", "h3")


# --------------------------------------------------------------------------
# Instances : de petites pages où les ex æquo et les chevauchements abondent
# --------------------------------------------------------------------------


@st.composite
def boites(draw: st.DrawFn) -> Boite:
    x0 = draw(st.integers(0, COTE - 6))
    y0 = draw(st.integers(0, COTE - 6))
    return (
        x0,
        y0,
        min(COTE, x0 + draw(st.integers(2, 14))),
        min(COTE, y0 + draw(st.integers(2, 14))),
    )


textes = st.text(alphabet="ab", min_size=1, max_size=4)


@st.composite
def cotes(draw: st.DrawFn, *, distinctes: bool = False) -> list[tuple[Boite, str]]:
    elements = draw(st.lists(st.tuples(boites(), textes), min_size=1, max_size=4))
    if distinctes:
        assume(len({b for b, _ in elements}) == len(elements))
    return elements


@st.composite
def instances(draw: st.DrawFn, *, distinctes: bool = False):  # type: ignore[no-untyped-def]
    """``(ref, hyp)`` : listes ``(id, boîte, texte)``. Les ids de l'hypothèse sont
    tirés dans un fonds commun avec la référence (ids partagés, croisés ou
    étrangers, au hasard) : ils ne doivent rien changer."""
    ref = draw(cotes(distinctes=distinctes))
    hyp = draw(cotes(distinctes=distinctes))
    ids = draw(st.permutations(POOL_IDS))
    return (
        [(f"r{i}", b, t) for i, (b, t) in enumerate(ref)],
        [(ids[i], b, t) for i, (b, t) in enumerate(hyp)],
    )


def _mise_en_page(elements, largeur=COTE, hauteur=COTE, echelle=1):  # type: ignore[no-untyped-def]
    """Les ``(id, boîte, texte)`` sur une page ``largeur × hauteur`` (à l'échelle
    ``echelle`` : mêmes positions relatives, autres pixels)."""
    return une_page(
        [
            (i, tuple(echelle * c for c in b), t)  # type: ignore[arg-type]
            for i, b, t in elements
        ],
        largeur * echelle,
        hauteur * echelle,
    )


# --------------------------------------------------------------------------
# 1. L'optimum est l'énumération exhaustive, quels que soient les ids
# --------------------------------------------------------------------------


@PROFIL
@given(instance=instances(), echelle_hyp=st.sampled_from((1, 2, 3)))
def test_m8__detection_egale_a_l_enumeration_exhaustive(instance, echelle_hyp) -> None:  # type: ignore[no-untyped-def]
    """M8 : ``(tp, fp, fn)`` de ``region_detection`` = ceux de l'**énumération
    exhaustive** des couplages admissibles, quels que soient les ids (partagés,
    croisés ou étrangers) et la taille en pixels de la page de l'hypothèse
    (admissibilité indépendante de la largeur de page)."""
    ref, hyp = instance
    # L'oracle travaille en repère commun : mettre l'hypothèse à l'échelle ×k (page
    # et coordonnées) ne change aucune position relative.
    attendu, _, _ = attendu_page(ref, hyp, COTE, COTE)
    observe = detection(_mise_en_page(ref), _mise_en_page(hyp, echelle=echelle_hyp))
    assert observe == attendu, (
        f"(tp, fp, fn) = {observe}, énumération exhaustive = {attendu} "
        f"(ref={ref}, hyp={hyp}, échelle de l'hypothèse ×{echelle_hyp})"
    )


@PROFIL
@given(instance=instances())
def test_m8_m4__region_cer_est_celui_d_un_optimum_enumere(instance) -> None:  # type: ignore[no-untyped-def]
    """M8 + M4 : le numérateur de ``region_cer`` (éditions sur les paires + texte
    d'hypothèse non apparié + texte de référence non apparié) est celui d'**un**
    des optima de l'énumération ; le dénominateur, les caractères de la
    référence. (Les optima ex æquo sont départagés par l'ordre géométrique
    canonique : leur départage exact est vérifié par l'invariance par
    permutation, plus bas.)"""
    ref, hyp = instance
    _, possibles, longueur = attendu_page(ref, hyp)
    erreurs, observee_longueur = erreurs_region_cer(
        _mise_en_page(ref), _mise_en_page(hyp)
    )
    assert observee_longueur == longueur
    assert erreurs in possibles, (
        f"errors = {erreurs}, optima énumérés → {sorted(possibles)} "
        f"(ref={ref}, hyp={hyp})"
    )


@PROFIL
@given(instance=instances(), permutation=st.permutations(POOL_IDS))
def test_m8__les_ids_n_interviennent_pas_sans_filiation(instance, permutation) -> None:  # type: ignore[no-untyped-def]
    """M8 : « quels que soient les ids ». Même géométrie, mêmes textes, ids de
    l'hypothèse **réattribués** (échangés, repris de la référence, ou neufs) :
    ``(tp, fp, fn)`` et ``region_cer`` identiques."""
    ref, hyp = instance
    autres = [(permutation[i], b, t) for i, (_, b, t) in enumerate(hyp)]
    mep_ref = _mise_en_page(ref)
    assert detection(mep_ref, _mise_en_page(hyp)) == detection(
        mep_ref, _mise_en_page(autres)
    )
    assert erreurs_region_cer(mep_ref, _mise_en_page(hyp)) == erreurs_region_cer(
        mep_ref, _mise_en_page(autres)
    )


@PROFIL
@given(
    instance=instances(distinctes=True), ordre_ref=st.randoms(), ordre_hyp=st.randoms()
)
def test_m8__invariant_par_permutation_des_declarations(
    instance, ordre_ref, ordre_hyp
) -> None:  # type: ignore[no-untyped-def]
    """M8 : « invariant par permutation ». Déclarer les régions de la référence
    ou de l'hypothèse dans un autre ordre ne change ni ``(tp, fp, fn)`` ni
    ``region_cer`` — y compris quand des optima ex æquo existent : leur
    départage est géométrique (page, y0, x0, y1, x1), jamais l'ordre du fichier.
    (Boîtes distinctes d'un même côté : sinon le critère 4 ne sépare pas deux
    régions superposées.)"""
    ref, hyp = instance
    ref2, hyp2 = list(ref), list(hyp)
    ordre_ref.shuffle(ref2)
    ordre_hyp.shuffle(hyp2)
    a = (_mise_en_page(ref), _mise_en_page(hyp))
    b = (_mise_en_page(ref2), _mise_en_page(hyp2))
    assert detection(*a) == detection(*b)
    assert erreurs_region_cer(*a) == erreurs_region_cer(*b), (
        f"ref={ref} → {ref2}, hyp={hyp} → {hyp2}"
    )


# --------------------------------------------------------------------------
# 2. Second oracle : linear_sum_assignment, sur les instances sans ex æquo
# --------------------------------------------------------------------------


@st.composite
def grandes_boites(draw: st.DrawFn) -> Boite:
    x0, y0 = draw(st.integers(0, 600)), draw(st.integers(0, 600))
    return (x0, y0, x0 + draw(st.integers(150, 400)), y0 + draw(st.integers(150, 400)))


@st.composite
def paires_grandes(draw: st.DrawFn):  # type: ignore[no-untyped-def]
    """Une référence et une hypothèse de grandes boîtes : l'hypothèse est faite de
    **copies décalées** de boîtes de la référence (sinon presque aucune paire
    n'est admissible et l'oracle ne vérifie rien)."""
    ref = draw(st.lists(st.tuples(grandes_boites(), textes), min_size=1, max_size=5))
    hyp = []
    for _ in range(draw(st.integers(1, 5))):
        (x0, y0, x1, y1), _t = draw(st.sampled_from(ref))
        # Décalages de ±40 sur des côtés d'au moins 150 : la copie garde des
        # côtés **strictement positifs** (≥ 70). Une boîte de côté non positif est
        # d'aire nulle, donc non localisée (§ 2.4 d) : hors de l'oracle.
        d = [draw(st.integers(-40, 40)) for _ in range(4)]
        hyp.append(
            (
                (max(0, x0 + d[0]), max(0, y0 + d[1]), x1 + d[2], y1 + d[3]),
                draw(textes),
            )
        )
    return ref, hyp


@PROFIL
@given(donnees=paires_grandes())
def test_m8__linear_sum_assignment_second_oracle_sans_ex_aequo(donnees) -> None:  # type: ignore[no-untyped-def]
    """M8 : sur une instance **sans ex æquo** (optimum unique sur les deux
    premiers critères), l'appariement publié est celui de
    ``linear_sum_assignment`` (poids = grande constante par paire admissible +
    IoU), et l'énumération exhaustive est d'accord avec lui — les deux oracles
    se contrôlent."""
    ref, hyp = donnees
    refs = items([(f"r{i}", b, t) for i, (b, t) in enumerate(ref)], 1200, 1200)
    hyps = items([(f"h{j}", b, t) for j, (b, t) in enumerate(hyp)], 1200, 1200)
    classement = tous_les_couplages(refs, hyps)
    # Optimum unique sur (nombre de paires, Σ IoU) ; l'écart est loin du bruit
    # flottant de scipy.
    meilleur = classement[0][0][:2]
    ex_aequo = [p for cle, p in classement if cle[:2] == meilleur]
    assume(len(ex_aequo) == 1)
    suivant = next((cle for cle, _ in classement if cle[:2] != meilleur), None)
    assume(
        suivant is None
        or (meilleur[0], float(meilleur[1])) > (suivant[0], float(suivant[1]) + 1e-9)
    )

    poids = np.zeros((len(refs), len(hyps)))
    for i, r in enumerate(refs):
        for j, h in enumerate(hyps):
            if admissible(r.boite, h.boite):
                poids[i, j] = (len(refs) + 1) + float(iou(r.boite, h.boite))
    lignes, colonnes = linear_sum_assignment(poids, maximize=True)
    paires_scipy = {
        (int(i), int(j))
        for i, j in zip(lignes, colonnes, strict=True)
        if poids[i, j] > 0
    }
    assert paires_scipy == set(ex_aequo[0]), (
        "les deux oracles divergent : oracle à corriger"
    )

    mep_ref = une_page([(f"r{i}", b, t) for i, (b, t) in enumerate(ref)], 1200, 1200)
    mep_hyp = une_page([(f"h{j}", b, t) for j, (b, t) in enumerate(hyp)], 1200, 1200)
    n = len(paires_scipy)
    assert detection(mep_ref, mep_hyp) == (n, len(hyps) - n, len(refs) - n)
    assert erreurs_region_cer(mep_ref, mep_hyp)[0] == erreurs_possibles(
        refs, hyps, sorted(paires_scipy)
    )


# --------------------------------------------------------------------------
# 3. Contre-exemples nommés de la contre-expertise
# --------------------------------------------------------------------------

#: ``k5_objectif_lexicographique.py`` (1) : une boîte dupliquée (un VLM qui répète
#: une région), la bonne et une fausse ; ni l'ordre alphabétique, ni l'ordre du
#: fichier ne doivent choisir : c'est la **distance d'édition** (critère 3).
BOITE_DOUBLEE: Boite = (0, 0, 100, 20)


@pytest.mark.parametrize(
    "fausse_d_abord", [True, False], ids=["fausse_puis_vraie", "vraie_puis_fausse"]
)
def test_m8__ex_aequo_geometrique_departage_par_la_distance_d_edition(
    fausse_d_abord: bool,
) -> None:
    """§ 2.4 a, critère 3 : la référence porte « Zurich » ; l'hypothèse répète la
    région (même boîte), « Aaaaaa » et « Zurich ». Les deux couplages ont même
    nombre de paires et même Σ IoU ; la distance d'édition choisit « Zurich » :
    numérateur 0 + 6 (« Aaaaaa » non apparié) = 6, quel que soit l'ordre
    déclaré (``k5_objectif_lexicographique.py``, 1)."""
    ref = une_page([("r", BOITE_DOUBLEE, "Zurich")], 100, 100)
    doublons = [("a", BOITE_DOUBLEE, "Aaaaaa"), ("z", BOITE_DOUBLEE, "Zurich")]
    hyp = une_page(doublons if fausse_d_abord else doublons[::-1], 100, 100)
    assert erreurs_region_cer(ref, hyp) == (6, 6)
    assert detection(ref, hyp) == (1, 1, 0)


def test_m8__vt_emboitee_le_nombre_de_paires_prime_sur_l_iou() -> None:
    """§ 2.4 a, critère 1 avant 2 (``k5_objectif_lexicographique.py``, 2) : r2 est
    emboîtée dans r1 (PAGE l'autorise). L'appariement qui retient la meilleure
    IoU (r1↔h1, 0,95) ne fait qu'une paire ; l'optimum en fait deux
    (r1↔h2 0,60 et r2↔h1 0,63) : tp = 2, et le CER par région est celui de ce
    couplage, 10/13."""
    r1, r2 = (0, 0, 100, 100), (0, 0, 100, 60)
    h1, h2 = (0, 0, 100, 95), (0, 40, 100, 100)
    ref = [("r1", r1, "AAAA BBBB"), ("r2", r2, "AAAA")]
    hyp = [("h1", h1, "AAAA BBBB"), ("h2", h2, "BBBB")]
    attendu, possibles, longueur = attendu_page(ref, hyp)
    assert attendu == (2, 0, 0) and possibles == {10} and longueur == 13  # oracle
    mep_ref, mep_hyp = une_page(ref), une_page(hyp)
    assert detection(mep_ref, mep_hyp) == (2, 0, 0)
    assert erreurs_region_cer(mep_ref, mep_hyp) == (10, 13)


def test_m8__piege_du_glouton_deux_par_deux() -> None:
    """Le contre-exemple minimal du glouton (``test_la_matching``) : A, B de la
    référence et X, Y de l'hypothèse ; le glouton donne A↔X (0,82) et laisse B
    sans paire admissible. L'optimum est A↔Y, B↔X : deux paires (tp = 2) et des
    textes parfaits sous cet appariement (``region_cer`` 0), quels que soient
    les ids — ici ceux de l'hypothèse sont ceux de la référence, **à
    contresens** (X, qui porte « beta », s'appelle A)."""
    a, b, x, y = (3, 0, 13, 7), (5, 0, 15, 7), (4, 0, 14, 7), (0, 0, 10, 7)
    ref = une_page([("A", a, "alpha"), ("B", b, "beta")], 128, 128)
    hyp = une_page([("A", x, "beta"), ("B", y, "alpha")], 128, 128)
    assert detection(ref, hyp) == (2, 0, 0)
    assert erreurs_region_cer(ref, hyp) == (0, 9)


# --------------------------------------------------------------------------
# 4. Admissibilité exacte, indépendante de la largeur de page
# --------------------------------------------------------------------------


def test_m8__seuil_inclusif_exact_quelle_que_soit_la_largeur_de_page() -> None:
    """§ 2.4 a, P17 (``k5_seuil_iou_flottant.py``) : une paire d'IoU **exactement**
    1/2 (r = [0, a], h = [0, 2a] sur une page de largeur W) est admissible
    (``2·|∩| ≥ |∪|``) pour **toute** largeur. L'IoU relative flottante
    (``x / W``) la rend tantôt 0,4999…, tantôt 0,5000… : la largeur de la page
    décidait du seuil."""
    refus = []
    for largeur in range(3, 200):
        for a in range(1, largeur // 2 + 1):
            ref = une_page([("r", (0, 0, a, 7), "x")], largeur, 7)
            hyp = une_page([("h", (0, 0, 2 * a, 7), "x")], largeur, 7)
            if detection(ref, hyp)[0] != 1:
                refus.append((largeur, a))
    assert not refus, (
        f"{len(refus)} paires d'IoU exactement 1/2 refusées selon la largeur de "
        f"page, la première : (W, a) = {refus[0]}"
    )


def test_m8__seuil_exact_entre_pages_de_dimensions_differentes() -> None:
    """§ 2.4 a : « en ``Fraction`` si les dimensions des pages diffèrent ». La
    référence est sur une page W×7, l'hypothèse sur une page (m·W)×7 ; les
    boîtes, en repère commun, ont une IoU exactement 1/2 — admissible, pour
    toute combinaison."""
    refus = []
    for largeur in range(3, 40):
        for m in (2, 3, 5, 7):
            for a in range(1, largeur // 2 + 1):
                ref = une_page([("r", (0, 0, a, 7), "x")], largeur, 7)
                # [0, 2a/W] dans le repère commun = [0, 2·a·m] sur une page m·W.
                hyp = une_page([("h", (0, 0, 2 * a * m, 7), "x")], largeur * m, 7)
                assert iou(
                    relative((0, 0, a, 7), largeur, 7),
                    relative((0, 0, 2 * a * m, 7), largeur * m, 7),
                ) == Fraction(1, 2)
                if detection(ref, hyp)[0] != 1:
                    refus.append((largeur, m, a))
    assert not refus, (
        f"{len(refus)} paires d'IoU 1/2 refusées, la première : (W, m, a) = {refus[0]}"
    )


def test_m8__juste_sous_le_seuil_n_est_pas_admissible_en_grands_entiers() -> None:
    """§ 2.4 a, P17 : en entiers, ``a/(2a+1) < 1/2`` strictement, même quand a
    dépasse 2⁵³ — où un flottant rend 0,5 exactement. La paire n'est pas
    admissible : ``tp = 0``."""
    a = 10**17
    largeur = 4 * a
    ref = une_page([("r", (0, 0, a, 7), "x")], largeur, 7)
    hyp = une_page([("h", (0, 0, 2 * a + 1, 7), "x")], largeur, 7)
    assert not admissible(
        relative((0, 0, a, 7), largeur, 7), relative((0, 0, 2 * a + 1, 7), largeur, 7)
    )
    assert detection(ref, hyp) == (0, 1, 1)


# --------------------------------------------------------------------------
# 5. Page par page
# --------------------------------------------------------------------------


def test_m8__le_calcul_se_fait_page_par_page() -> None:
    """§ 2.4 a : « Le calcul se fait page par page ». p1 : bloc en haut côté
    référence, en bas côté hypothèse ; p2 : l'inverse. Aucune région n'est
    retrouvée **sur sa page** : tp = 0 (les pages aplaties en une seule liste
    de boîtes en apparieraient deux)."""
    haut, bas = (0, 0, 128, 60), (0, 64, 128, 124)
    ref = mise_en_page(
        page([region("a", haut, "x")], 128, 128),
        page([region("b", bas, "y")], 128, 128),
    )
    hyp = mise_en_page(
        page([region("a", bas, "x")], 128, 128),
        page([region("b", haut, "y")], 128, 128),
    )
    assert detection(ref, hyp) == (0, 2, 2)


def test_m8_m4__des_ids_locaux_a_la_page_ne_s_ecrasent_pas() -> None:
    """M4 : les identifiants peuvent se répéter d'une page à l'autre (rien dans le
    domaine ne l'interdit). Deux pages ``r1`` : « alpha » et « beta » ; l'hypothèse
    se trompe entièrement sur la première (« XXXXX ») : 5 éditions sur 9
    caractères de référence. Un dictionnaire ``{id: texte}`` global (``_region_texts``)
    écrase la page 1 par la page 2."""

    def pg(texte: str):  # type: ignore[no-untyped-def]
        return page([region("r1", (0, 0, 128, 60), texte)], 128, 128)

    ref = mise_en_page(pg("alpha"), pg("beta"))
    hyp = mise_en_page(pg("XXXXX"), pg("beta"))
    assert erreurs_region_cer(ref, hyp) == (5, 9)


def test_m8__une_mise_en_page_repetee_page_a_page_est_parfaite() -> None:
    """Deux pages de même gabarit, ids étrangers, transcription parfaite : chaque
    page s'apparie avec **elle-même** (CER par région 0, détection 1,0)."""

    def pg(rid: str, texte: str):  # type: ignore[no-untyped-def]
        return page([region(rid, (0, 0, 128, 60), texte)], 128, 128)

    ref = mise_en_page(pg("p1_r1", "alpha"), pg("p2_r1", "beta"))
    hyp = mise_en_page(pg("b1", "alpha"), pg("b2", "beta"))
    assert detection(ref, hyp) == (2, 0, 0)
    assert erreurs_region_cer(ref, hyp) == (0, 9)


def test_oracle__le_producteur_d_items_est_coherent() -> None:
    """Garde de l'oracle (pas du produit) : ``Item`` reflète bien l'IoU exacte
    d'un cas fait à la main (r = [0,10], h = [1,11] pleine hauteur : 9/11)."""
    r = Item(relative((0, 0, 10, 1), 20, 1))
    h = Item(relative((1, 0, 11, 1), 20, 1))
    assert iou(r.boite, h.boite) == Fraction(9, 11)
    # et le piège du glouton : l'optimum énuméré fait deux paires.
    piege_r = [("A", (3, 0, 13, 7), "a"), ("B", (5, 0, 15, 7), "b")]
    piege_h = [("X", (4, 0, 14, 7), "b"), ("Y", (0, 0, 10, 7), "a")]
    assert attendu_page(piege_r, piege_h, 128, 128)[0] == (2, 0, 0)
