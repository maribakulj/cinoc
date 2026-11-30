"""Tranche I · A3 : SF, le changement de signe exact (``CONTRATS.md`` § 2.1 d).

Procédure **validée** pour les familles à dénominateur de référence : SF
échange A et B dans chaque unité. Δ micro : r_d(δ) = e_d − δ·n_d ; Δ macro :
d_d(δ) = r_A,d − r_B,d − δ ; p = p(0) ; IC = {δ : p(δ) > α}, d'un seul tenant.

Les oracles sont écrits ici (``_inference.p_sf``, ``ic_sf`` : énumération des
2^n échanges ; ``p_tirages`` : le tirage de ``PCG64(seed)``) et n'appellent pas
Cinoc. Les tests lisent la ligne ``paired_inference`` de (vue, métrique,
estimande, paire ordonnée) : le premier pipeline est A, Δ = A − B (§ 2.1 d,
Précisions tranche I). Chaque test déclare ses hypothèses (``tout_declarer``) :
aucune ligne n'est calculée par défaut hors famille.

Revue portée : ``k1_permutation_cer_temoin.py``, ``n1_n2_procedure_unique.py``
(a), ``r3_sf_inversion.py`` (1) (2), ``r4_levier_echappatoire.py`` (le levier
n'est pas une condition de validité).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from tests.adversarial.inference._inference import (
    ALPHA,
    B_MIN,
    MM,
    Doc,
    clopper_pearson,
    doc_texte,
    enregistrement,
    ic_sf,
    jeu_cer,
    kish,
    monter,
    p_sf,
    p_sf_grand_n,
    p_tirages,
    vue_texte,
)

pytestmark = pytest.mark.tranche("I")

PAIRE = ("A", "B")


_jeu = jeu_cer


def _e_n(docs: list[Doc]) -> tuple[list[int], list[int]]:
    """(e_d, n_d) du Δ micro A − B : différences d'erreurs, longueurs de référence."""
    return [d.err["A"] - d.err["B"] for d in docs], [d.n for d in docs]  # type: ignore[operator]


def _d_macro(docs: list[Doc]) -> list[float]:
    """d_d = r_A,d − r_B,d sur D^M (références non vides)."""
    return [
        d.err["A"] / d.n - d.err["B"] / d.n  # type: ignore[operator]
        for d in docs
        if d.n > 0
    ]


# Jeux : mixte n = 9 ; mixte n = 12 ; A pire sur les 7 documents (p minimale
# 2^(1 − 7)) ; A pire sur 10 documents (2^(1 − 10)).
UNANIME_7 = [doc_texte(i, 80, A=9 + i, B=2) for i in range(7)]
UNANIME_10 = [doc_texte(i, 100, A=10 + i, B=3) for i in range(10)]
JEUX = {
    "mixte_9": _jeu(11, 9, ecart=0.01),
    "mixte_12": _jeu(23, 12, ecart=0.01),
    "unanime_7": UNANIME_7,
    "unanime_10": UNANIME_10,
}


@pytest.mark.parametrize("nom", sorted(JEUX))
def test_sf_micro__p_egale_enumeration_exacte(tmp_path: Path, nom: str) -> None:
    """A3, § 2.1 d : la p du Δ micro du CER est le changement de signe exact de
    r_d = e_d − 0·n_d, énuméré sur les 2^n échanges (oracle indépendant). Quand
    A est pire sur toutes les unités, p = 2^(1 − n) : la plus petite p que SF
    puisse rendre (``unanime_7`` : 0,015625)."""
    docs = JEUX[nom]
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM
    )
    e, _ = _e_n(docs)
    attendu = p_sf([float(x) for x in e])
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    assert rec.p() == pytest.approx(attendu, abs=1e-12)
    assert rec.delta() == pytest.approx(sum(e) / sum(d.n for d in docs), abs=1e-12)
    assert (rec.unite(), rec.n_units(), rec.n_draws()) == ("document", len(docs), None)
    if nom.startswith("unanime"):
        assert attendu == pytest.approx(2.0 ** (1 - len(docs)))


@pytest.mark.parametrize("nom", ["mixte_9", "unanime_7"])
def test_sf_macro__p_egale_enumeration_exacte(tmp_path: Path, nom: str) -> None:
    """A3, § 2.1 d : la p du Δ macro est le changement de signe exact de
    d_d = r_A,d − r_B,d sur D^M_AB."""
    docs = JEUX[nom]
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM
    )
    rec = enregistrement(resultat, "v", "cer", "macro", *PAIRE)
    d = _d_macro(docs)
    assert rec.p() == pytest.approx(p_sf(d), abs=1e-12)
    assert rec.delta() == pytest.approx(sum(d) / len(d), abs=1e-12)


@pytest.mark.parametrize("nom", ["mixte_9", "mixte_12"])
def test_sf_micro__ic_egale_inversion_du_meme_test(tmp_path: Path, nom: str) -> None:
    """A3 : l'IC du Δ micro est {δ : p(δ) > α} pour r_d(δ) = e_d − δ·n_d, le
    même test que la p (``r3_sf_inversion`` (1)). Bornes comparées à l'inversion
    énumérée à la main."""
    docs = JEUX[nom]
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM
    )
    e, n = _e_n(docs)
    bas, haut = ic_sf([float(x) for x in e], [float(x) for x in n])
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    ic = rec.ic()
    assert ic is not None, "aucun IC publié pour le Δ micro (SF par inversion)"
    assert ic == pytest.approx((bas, haut), abs=1e-9)


def test_sf_macro__ic_egale_inversion_du_meme_test(tmp_path: Path) -> None:
    """A3 : même chose pour le Δ macro, d_d(δ) = r_A,d − r_B,d − δ."""
    docs = JEUX["mixte_9"]
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM
    )
    d = _d_macro(docs)
    bas, haut = ic_sf(d, [1.0] * len(d))
    ic = enregistrement(resultat, "v", "cer", "macro", *PAIRE).ic()
    assert ic is not None, "aucun IC publié pour le Δ macro (SF par inversion)"
    assert ic == pytest.approx((bas, haut), abs=1e-9)


@pytest.mark.parametrize(
    ("graine", "ecart"), [(3, 0.05), (8, 0.0), (15, 0.02), (21, 0.05)]
)
def test_sf_micro__p_et_ic_se_contredisent_jamais(
    tmp_path: Path, graine: int, ecart: float
) -> None:
    """A3 (``n1_n2_procedure_unique`` (a)) : p(0) ≤ α ⇔ 0 ∉ IC, et l'IC est d'un
    seul tenant : tout δ intérieur est accepté par le test, tout δ extérieur
    rejeté (oracle sur une grille)."""
    docs = _jeu(graine, 8, ecart=ecart)
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM
    )
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    ic = rec.ic()
    assert ic is not None and rec.p() is not None
    bas, haut = ic
    zero_dans_ic = bas <= 0.0 <= haut
    assert (rec.p() <= ALPHA) == (not zero_dans_ic), (rec.p(), ic)
    e, n = _e_n(docs)
    ev, nv = np.asarray(e, float), np.asarray(n, float)
    largeur = max(abs(ev.sum() / nv.sum()), 0.05)
    for delta in np.linspace(-3 * largeur, 3 * largeur, 61):
        accepte = p_sf(ev - delta * nv) > ALPHA
        # hors des bornes publiées : rejeté ; à l'intérieur : accepté (aux
        # bornes elles-mêmes, ouvertes ou fermées, le contrat ne tranche pas)
        if delta < bas - 1e-9 or delta > haut + 1e-9:
            assert not accepte, f"δ = {delta:.4f} accepté hors de l'IC {ic}"
        elif bas + 1e-9 < delta < haut - 1e-9:
            assert accepte, f"δ = {delta:.4f} rejeté dans l'IC {ic}"


def test_sf_micro__ic_non_borne_avec_pages_a_reference_vide(tmp_path: Path) -> None:
    """A3 (``r3_sf_inversion`` (2)) : huit unités dont trois pages à **référence
    vide** (n_d = 0, au support du micro : leurs insertions comptent). Quand δ
    croît, seules les parties faites de pages vides restent extrêmes :
    p(+∞) = 2·2^(3 − 8) = 0,0625 > α. L'IC {δ : p(δ) > α} n'a donc pas de borne
    haute **alors que n = 8 > 5** : il se publie non borné, et sa borne basse
    est celle de l'inversion énumérée. p(0) ≤ α (A pire partout)."""
    docs = [
        doc_texte(0, 0, A=4, B=0),
        doc_texte(1, 0, A=6, B=0),
        doc_texte(2, 0, A=0, B=1),
        *[
            doc_texte(i, 100, A=a, B=0)
            for i, a in zip(range(3, 8), (9, 7, 8, 10, 6), strict=True)
        ],
    ]
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM
    )
    e, n = _e_n(docs)
    assert e == [4, 6, -1, 9, 7, 8, 10, 6]
    bas, haut = ic_sf([float(x) for x in e], [float(x) for x in n])
    assert haut == float("inf"), "précondition : l'oracle voit l'IC non borné"
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    assert (rec.n_units(), rec.n_nonzero()) == (8, 8)  # 3 pages vides, e_d ≠ 0
    assert rec.p() == pytest.approx(p_sf([float(x) for x in e]), abs=1e-12)
    assert rec.p() <= ALPHA
    assert rec.ic_non_borne(), f"IC publié {rec.ic()} : attendu non borné au-dessus"
    ic = rec.ic()
    assert ic is not None and ic[0] == pytest.approx(bas, abs=1e-9)


def test_sf_micro__le_levier_n_est_pas_une_condition_de_validite(
    tmp_path: Path,
) -> None:
    """B9a (``r4_levier_echappatoire``, ``d1_d3_options`` (1)) : n_eff_réf =
    (Σ r_d)² / Σ r_d² sur la **référence** est un diagnostic descriptif, pas une
    condition de validité. Trente documents dont un de 2 000 caractères (les
    autres 20) : n_eff_réf ≈ 1,66, très inférieur à 20 ; SF reste publié avec sa
    p exacte, et le diagnostic est publié à côté, calculé sur la référence."""
    docs = [doc_texte(0, 2000, A=40, B=10)] + [
        doc_texte(i, 20, A=2 + i % 2, B=1) for i in range(1, 30)
    ]
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM
    )
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    assert not rec.non_estimable(), "le faible levier de la référence ne bloque pas SF"
    assert rec.p() is not None
    assert rec.n_eff_ref() == pytest.approx(kish([d.n for d in docs]))
    assert kish([d.n for d in docs]) < 2.0


def test_sf__niveau_sous_echangeabilite(tmp_path: Path) -> None:
    """A3, ``k1_permutation_cer_temoin`` : sous H0 (A et B **échangeables** dans
    chaque unité : deux tirages indépendants d'une même loi de Poisson, d'intensité
    propre au document), SF rejette au plus α (≈ 0,035 attendu à n = 8). 90 jeux de
    8 documents ; on exige que la borne basse de Clopper-Pearson du taux de rejet
    n'excède pas α : un test de niveau supérieur est démasqué, un test valide ne
    l'est pas."""
    rng = np.random.default_rng(2)
    rejets = 0
    jeux = 90
    for j in range(jeux):
        docs = []
        for i, intensite in enumerate(rng.integers(5, 40, 8)):
            ea, eb = (int(rng.poisson(intensite)) for _ in range(2))
            docs.append(doc_texte(i, 200, A=ea, B=eb))
        racine = tmp_path / f"jeu{j}"
        racine.mkdir()
        rec = enregistrement(
            monter(racine, docs, PAIRE).executer(
                vue_texte("cer"), tout_declarer=MM, analyses=None
            ),
            "v",
            "cer",
            "micro",
            *PAIRE,
        )
        assert rec.p() is not None
        rejets += rec.p() <= ALPHA  # type: ignore[operator]
    bas, _ = clopper_pearson(rejets, jeux)
    assert bas <= ALPHA, f"SF rejette {rejets}/{jeux} sous H0 (borne basse {bas:.3f})"


@pytest.mark.parametrize("graine", [4, 9, 17, 25, 33, 41])
def test_sf__a_cinq_unites_aucun_rejet_n_est_possible(
    tmp_path: Path, graine: int
) -> None:
    """A3, ``n1_n2_procedure_unique`` (a) (n = 5) : avec cinq unités, la plus
    petite p de SF est 2^(1 − 5) = 0,0625 > α : quel que soit le jeu (ici, A pire
    de plus en plus), p > α et l'IC {δ : p(δ) > α} n'est borné d'aucun côté (cinq
    unités à n_d > 0 : p(±∞) = 0,0625). Le niveau à n = 5 est donc nul."""
    docs = jeu_cer(graine, 5, ecart=0.08)
    rec = enregistrement(
        monter(tmp_path, docs, PAIRE).executer(vue_texte("cer"), tout_declarer=MM),
        "v",
        "cer",
        "micro",
        *PAIRE,
    )
    assert rec.n_nonzero() == sum(1 for d in docs if d.err["A"] != d.err["B"])
    assert rec.p() is not None and rec.p() >= 0.0625 - 1e-12
    assert rec.p() > ALPHA
    assert rec.ic() == (-float("inf"), float("inf")), f"IC publié {rec.ic()}"


# --------------------------------------------------------------------------
# Tirages (2^n > 2^16) : B, graine, p = (k + 1)/(B + 1)
# --------------------------------------------------------------------------


def _vingt_documents() -> list[Doc]:
    rng = np.random.default_rng(31)
    return [
        doc_texte(i, int(n), A=int(a), B=int(b))
        for i, (n, a, b) in enumerate(
            zip(
                rng.integers(40, 160, 20),
                rng.integers(2, 14, 20),
                rng.integers(0, 10, 20),
                strict=True,
            ),
            start=1,
        )
    ]


def test_sf_tirages__b_graine_et_unite_publies(tmp_path: Path) -> None:
    """§ 2.1 d, Précisions : vingt unités (2^20 > 2^16) : SF tire ses échanges,
    B = max(9 999, ⌈m/α⌉ − 1) = 9 999 pour m = 2, avec la graine déclarée ;
    ``n_draws`` et ``seed`` sont publiés. En énumération (n ≤ 16), les deux
    valent ``None``."""
    docs = _vingt_documents()
    resultat = monter(tmp_path / "t", docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM, graine=7
    )
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    assert (rec.n_draws(), rec.graine()) == (B_MIN, 7)
    petit = enregistrement(
        monter(tmp_path / "e", JEUX["mixte_9"], PAIRE).executer(
            vue_texte("cer"), tout_declarer=MM, graine=7
        ),
        "v",
        "cer",
        "micro",
        *PAIRE,
    )
    assert (petit.n_draws(), petit.graine()) == (None, None)


def test_sf_tirages__p_proche_de_la_p_exacte_a_l_erreur_monte_carlo(
    tmp_path: Path,
) -> None:
    """A3 : la p tirée est une estimation de la p exacte (rencontre au milieu sur
    les 2^20 échanges) à l'erreur Monte-Carlo près, avec le B **publié** :
    |p̂ − p| ≤ 5·√(p(1 − p)/B) + 1/(B + 1). Ne dépend d'aucune convention de
    tirage."""
    docs = _vingt_documents()
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM, graine=7
    )
    e, _ = _e_n(docs)
    exacte = p_sf_grand_n([float(x) for x in e])
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    b = rec.n_draws()
    assert b is not None and rec.p() is not None
    marge = 5 * (exacte * (1 - exacte) / b) ** 0.5 + 1 / (b + 1)
    assert abs(rec.p() - exacte) <= marge, (rec.p(), exacte, marge)


def test_sf_tirages__p_reproduite_bit_a_bit(tmp_path: Path) -> None:
    """§ 2.1 d, Précisions : vecteurs de signes tirés par
    ``Generator(PCG64(seed))`` sur les unités **triées par id**, p = (k + 1)/(B +
    1), k = nombre de tirages avec |T*| ≥ |T|. L'oracle (``p_tirages``) refait le
    tirage : la p publiée lui est **égale**, bit à bit (§ 2.1 d, Complément : un
    seul appel ``integers(0, 2, size=(B, n))``, signe = 1 − 2·bit). Micro (e_d
    entiers) et macro (d_d = r_A,d − r_B,d, unités triées par id)."""
    docs = _vingt_documents()
    for graine in (0, 7):
        resultat = monter(tmp_path / str(graine), docs, PAIRE).executer(
            vue_texte("cer"), tout_declarer=MM, graine=graine
        )
        e, _ = _e_n(sorted(docs, key=lambda d: d.id))
        rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
        assert rec.p() == p_tirages([float(x) for x in e], graine, B_MIN), graine
        macro = enregistrement(resultat, "v", "cer", "macro", *PAIRE)
        d = _d_macro(sorted(docs, key=lambda d: d.id))
        assert macro.p() == p_tirages(d, graine, B_MIN), ("macro", graine)
