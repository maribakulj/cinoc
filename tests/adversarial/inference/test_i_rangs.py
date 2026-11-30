"""Tranche I · A5, B5 : les analyses de rangs (``CONTRATS.md`` § 2.1 d, § 3 A5).

La permutation des rangs est une procédure **validée** (exacte) : Wilcoxon par
paire sur D^M_AB (``zero_method="wilcox"``, ``method=PermutationMethod``
**explicite**, jamais ``auto``), Friedman et Nemenyi sur D^M_F si k ≥ 3. Elle
est publiée dans son **propre payload**, ``rank_analyses``, jamais dans
``paired_inference`` (B5). Rangs sur ``Fraction`` : les ex æquo exacts sont
préservés. Variance nulle → « non calculé », avec son motif. Précisions
(§ 2.1 d, tranche I) : énumération si 2^n_nonnulles ≤ 2^16, sinon
``PermutationMethod(n_resamples=B, random_state=seed)`` ; |D^M_AB| et le nombre de
différences non nulles sont publiés ; ``MIN_SUPPORT`` est supprimé ; Friedman :
permutation des rangs par document (énumérée si (k!)^n ≤ 2^16, sinon tirée),
**jamais** le χ² ; Nemenyi : loi de permutation de max |R_a − R_b|.

Oracles : énumération exacte sur les rangs moyens (``wilcoxon_exact``,
``friedman_exact`` : aucun appel à Cinoc), ``scipy.stats.wilcoxon`` pour montrer
que ``auto`` ne rend pas la même p (``r2_p4_wilcoxon_auto.py``,
``n8_wilcoxon_methode_explicite.py``, ``k1_rangs_ex_aequo.py``).
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

from tests.adversarial.inference._inference import (
    MM,
    Doc,
    analyse_de_rangs,
    doc_texte,
    enregistrement,
    friedman_exact,
    friedman_scipy,
    monter,
    nemenyi_exact,
    rangs_publies,
    vue_texte,
    wilcoxon_exact,
)

pytestmark = pytest.mark.tranche("I")

LONGUEUR = 64  # 2^6 : e/64 est exact en binaire, les ex æquo flottants sont exacts


def _docs_differences(differences: list[int], base: int = 4) -> list[Doc]:
    """Un document de 64 caractères par différence : B fait ``base`` erreurs,
    A fait ``base + d`` (CER = e/64, exact)."""
    return [
        doc_texte(i, LONGUEUR, A=base + d, B=base) for i, d in enumerate(differences)
    ]


#: n = 7 avec ex æquo (``n8_wilcoxon_methode_explicite``) ; n = 16 dont 2 zéros
#: et 14 différences non nulles : scipy ``auto`` y bascule sur l'asymptotique
#: (p = 0,0669) alors que la permutation exacte donne 0,0829.
DIFF_7 = [1, 1, -1, 1, -1, 2, 3]
DIFF_16 = [1, 1, -1, 1, -1, 2, 3, 2, -2, 1, 1, 3, -1, 2, 0, 0]


@pytest.mark.parametrize(
    "differences", [DIFF_7, DIFF_16], ids=["n7_ex_aequo", "n16_ex_aequo_et_zeros"]
)
def test_wilcoxon__permutation_exacte_explicite_sur_rangs_moyens(
    tmp_path: Path, differences: list[int]
) -> None:
    """A5, B5 : la p du Wilcoxon d'une paire est l'énumération exacte des 2^n
    signes sur les rangs moyens, différences nulles écartées. Pour n = 16 (14
    non nulles), ``method="auto"`` de scipy rend 0,0669 (asymptotique) : la p
    publiée doit être 0,0829, la permutation, pas l'approximation."""
    resultat = monter(tmp_path, _docs_differences(differences), ("A", "B")).executer(
        vue_texte("cer")
    )
    attendu = wilcoxon_exact([Fraction(d, LONGUEUR) for d in differences])
    rangs = analyse_de_rangs(resultat, "v", "cer", ("A", "B"))
    assert attendu is not None
    assert rangs.p() == pytest.approx(attendu, abs=1e-12)


def test_wilcoxon__auto_de_scipy_ne_rend_pas_la_permutation() -> None:
    """Précondition du test précédent, vérifiée contre scipy seul : sur DIFF_16,
    ``auto`` et la permutation explicite diffèrent (``r2_p4_wilcoxon_auto``)."""
    d = np.array(DIFF_16) / LONGUEUR
    auto = stats.wilcoxon(d, zero_method="wilcox").pvalue
    explicite = stats.wilcoxon(
        d, zero_method="wilcox", method=stats.PermutationMethod(n_resamples=np.inf)
    ).pvalue
    assert abs(auto - explicite) > 0.01
    assert explicite == pytest.approx(
        wilcoxon_exact([Fraction(x, LONGUEUR) for x in DIFF_16]), abs=1e-12
    )


#: (N, e_A, e_B) : |e_A/N − e_B/N| = 1/10 **exactement** pour les dix documents,
#: mais 0,09999999999999998, …99 ou 0,1 en flottants (``k1_rangs_ex_aequo`` (4)).
EX_AEQUO_EXACTS = [
    (10, 1, 0),
    (30, 5, 2),
    (30, 7, 4),
    (10, 2, 1),
    (50, 4, 9),
    (70, 10, 3),
    (70, 8, 15),
    (30, 6, 9),
    (70, 13, 20),
    (50, 7, 12),
]


def test_wilcoxon__les_ex_aequo_exacts_ne_sont_pas_casses_par_le_flottant(
    tmp_path: Path,
) -> None:
    """A5 : « ex æquo exacts préservés » (rangs sur ``Fraction``). Les dix
    différences valent exactement ±1/10 : tous les rangs sont égaux (5,5), la p
    ne dépend que du nombre de signes + (5 sur 10 : p = 1). En flottants, les
    différences se départagent en dernier chiffre et la même énumération rend
    0,3203 : Cinoc doit rendre 1,0."""
    docs = [doc_texte(i, n, A=a, B=b) for i, (n, a, b) in enumerate(EX_AEQUO_EXACTS)]
    exact = [Fraction(a, n) - Fraction(b, n) for n, a, b in EX_AEQUO_EXACTS]
    flottant = np.array([a / n - b / n for n, a, b in EX_AEQUO_EXACTS])
    assert wilcoxon_exact(exact) == pytest.approx(1.0)
    assert stats.wilcoxon(
        flottant,
        zero_method="wilcox",
        method=stats.PermutationMethod(n_resamples=np.inf),
    ).pvalue == pytest.approx(0.3203125), "précondition : le flottant casse l'égalité"
    resultat = monter(tmp_path, docs, ("A", "B")).executer(vue_texte("cer"))
    assert analyse_de_rangs(resultat, "v", "cer", ("A", "B")).p() == pytest.approx(1.0)


def test_rangs__payload_propre_distinct_de_paired_inference(tmp_path: Path) -> None:
    """B5 : l'analyse de rangs a son propre payload, ``rank_analyses`` ; les lignes
    de ``paired_inference`` (SF du micro et du macro) ne portent aucun test de
    rangs."""
    resultat = monter(tmp_path, _docs_differences(DIFF_16), ("A", "B")).executer(
        vue_texte("cer"), tout_declarer=MM
    )
    rangs = analyse_de_rangs(resultat, "v", "cer", ("A", "B"))
    assert rangs.genre == "rank_analyses" and rangs.test() == "wilcoxon"
    for estimande in MM:
        sf = enregistrement(resultat, "v", "cer", estimande, "A", "B")
        assert sf.genre == "paired_inference" and "test" not in sf.noeud


def _trois(differences_b: list[int], differences_c: list[int]) -> list[Doc]:
    return [
        doc_texte(i, LONGUEUR, A=4, B=4 + b, C=4 + c)
        for i, (b, c) in enumerate(zip(differences_b, differences_c, strict=True))
    ]


def test_friedman__seulement_si_k_au_moins_3(tmp_path: Path) -> None:
    """A5 : « Friedman seulement si k ≥ 3 ». Deux pipelines : aucune analyse de
    Friedman (le Wilcoxon est l'analyse de la paire). Trois : une analyse de
    Friedman sur la famille, et un Wilcoxon par paire."""
    deux = monter(tmp_path / "deux", _docs_differences(DIFF_7), ("A", "B"))
    resultat2 = deux.executer(vue_texte("cer"))
    assert rangs_publies(resultat2, "v", "cer") == {"wilcoxon"}
    docs3 = _trois(DIFF_7, [-d for d in DIFF_7[::-1]])
    resultat3 = monter(tmp_path / "trois", docs3, ("A", "B", "C")).executer(
        vue_texte("cer")
    )
    assert analyse_de_rangs(resultat3, "v", "cer", ("A", "B", "C")).test() == "friedman"
    for paire in (("A", "B"), ("A", "C"), ("B", "C")):
        assert analyse_de_rangs(resultat3, "v", "cer", paire).test() == "wilcoxon"


def _colonnes_lignes(
    docs: list[Doc], noms: tuple[str, ...]
) -> tuple[list[list[Fraction]], list[list[Fraction]]]:
    colonnes = [
        [Fraction(d.err[nom], LONGUEUR) for d in docs]  # type: ignore[arg-type]
        for nom in noms
    ]
    lignes = [[colonnes[j][i] for j in range(len(noms))] for i in range(len(docs))]
    return colonnes, lignes


def test_friedman__p_par_permutation_des_rangs_jamais_chi2(tmp_path: Path) -> None:
    """§ 2.1 d, Précisions : la p de Friedman est la permutation des rangs dans
    chaque document, **énumérée** si (k!)^n ≤ 2^16 (ici 3 pipelines, 6 documents :
    6⁶ = 46 656) ; jamais l'approximation du χ² de ``scipy.friedmanchisquare``
    (ici 0,311 contre 0,430 exacte). Oracle : énumération sur ``Fraction``."""
    docs = _trois([1, 2, -1, 3, 2, 4], [2, -1, 3, 1, 4, -2])
    colonnes, lignes = _colonnes_lignes(docs, ("A", "B", "C"))
    exact = friedman_exact(lignes)
    chi2 = friedman_scipy([[float(x) for x in col] for col in colonnes])
    assert abs(exact - chi2) > 0.05, "précondition : exact ≠ χ²"
    resultat = monter(tmp_path, docs, ("A", "B", "C")).executer(vue_texte("cer"))
    rangs = analyse_de_rangs(resultat, "v", "cer", ("A", "B", "C"))
    assert rangs.p() == pytest.approx(exact, abs=1e-12)
    assert rangs.n_draws() is None


def test_friedman__tire_au_dela_de_2_puissance_16_a_l_erreur_monte_carlo_pres(
    tmp_path: Path,
) -> None:
    """§ 2.1 d, Précisions : (k!)^n > 2^16 (3 pipelines, 7 documents : 6⁷ =
    279 936) : la permutation est **tirée** (même B, même graine que SF) ; la p
    est celle de l'énumération exacte à l'erreur Monte-Carlo près, avec le B
    publié ; ``n_draws`` et ``seed`` sont publiés."""
    docs = [
        doc_texte(i, LONGUEUR, A=4, B=4 + b, C=4 + c)
        for i, (b, c) in enumerate(
            zip([1, 2, 0, 3, 2, 4, 1], [2, 0, 3, 1, 4, 0, 2], strict=True)
        )
    ]
    _, lignes = _colonnes_lignes(docs, ("A", "B", "C"))
    exact = friedman_exact(lignes)
    resultat = monter(tmp_path, docs, ("A", "B", "C")).executer(
        vue_texte("cer"), tout_declarer=MM, graine=5
    )
    rangs = analyse_de_rangs(resultat, "v", "cer", ("A", "B", "C"))
    b = rangs.n_draws()
    assert b is not None and b >= 9999 and rangs.graine() == 5
    marge = 5 * (exact * (1 - exact) / b) ** 0.5 + 1 / (b + 1)
    assert rangs.p() is not None and abs(rangs.p() - exact) <= marge


def test_nemenyi__p_par_permutation_du_maximum(tmp_path: Path) -> None:
    """§ 2.1 d, Précisions : Nemenyi = la loi de permutation de max_{a<b} |R_a −
    R_b| sous la même permutation des rangs ; la p de la paire (a, b) est
    P(max ≥ |R_a − R_b| observé). Oracle : énumération (3 pipelines, 6
    documents). Le champ ``pairwise`` (``a``, ``b``, ``p``) est une forme choisie
    par le test (question remontée)."""
    docs = _trois([1, 2, -1, 3, 2, 4], [2, -1, 3, 1, 4, -2])
    _, lignes = _colonnes_lignes(docs, ("A", "B", "C"))
    attendu = nemenyi_exact(lignes)
    resultat = monter(tmp_path, docs, ("A", "B", "C")).executer(vue_texte("cer"))
    rangs = analyse_de_rangs(resultat, "v", "cer", ("A", "B", "C"))
    noms = ("A", "B", "C")
    for (a, b), p in attendu.items():
        assert rangs.pairwise(noms[a], noms[b]) == pytest.approx(p, abs=1e-12)


def test_wilcoxon__variance_nulle_est_non_calculee_avec_son_motif(
    tmp_path: Path,
) -> None:
    """A5, ``k1_rangs_ex_aequo`` (2) : deux pipelines aux sorties **identiques**
    gardés dans la spec : leur Wilcoxon est « non calculé », avec un motif, et
    ne rend ni p ni erreur ; le Wilcoxon des autres paires est calculé."""
    docs = [
        doc_texte(i, LONGUEUR, A=4 + d, A2=4 + d, B=4) for i, d in enumerate(DIFF_7)
    ]
    resultat = monter(tmp_path, docs, ("A", "A2", "B")).executer(vue_texte("cer"))
    identiques = analyse_de_rangs(resultat, "v", "cer", ("A", "A2"))
    assert identiques.p() is None and identiques.motif() != "", identiques.noeud
    autre = analyse_de_rangs(resultat, "v", "cer", ("A", "B"))
    assert autre.p() is not None


def test_friedman__pipelines_tous_identiques_non_calcule(tmp_path: Path) -> None:
    """A5, ``k1_rangs_ex_aequo`` (2) : trois pipelines identiques : Friedman
    indéfini → « non calculé », avec son motif, sans p."""
    docs = [
        doc_texte(i, LONGUEUR, A=4 + d, A2=4 + d, A3=4 + d)
        for i, d in enumerate(DIFF_7)
    ]
    resultat = monter(tmp_path, docs, ("A", "A2", "A3")).executer(vue_texte("cer"))
    rangs = analyse_de_rangs(resultat, "v", "cer", ("A", "A2", "A3"))
    assert rangs.p() is None and rangs.motif() != ""


def test_rangs__supports_apparie_pour_wilcoxon_et_global_pour_friedman(
    tmp_path: Path,
) -> None:
    """§ 2.1 c : Wilcoxon sur D^M_AB, Friedman sur D^M_F. C échoue sur d03 :
    le Wilcoxon de (A, B) garde les dix documents à référence non vide ; le
    Friedman perd d03 (9 blocs). Une page à référence vide (d10) sort de tous."""
    docs = [
        doc_texte(i, LONGUEUR, A=4 + (i % 4), B=2 + (i % 3), C=None if i == 3 else 5)
        for i in range(10)
    ] + [doc_texte(10, 0, A=0, B=0, C=0)]
    resultat = monter(tmp_path, docs, ("A", "B", "C")).executer(vue_texte("cer"))
    assert analyse_de_rangs(resultat, "v", "cer", ("A", "B")).n_documents() == 10
    assert analyse_de_rangs(resultat, "v", "cer", ("A", "B", "C")).n_documents() == 9


def test_wilcoxon__effectifs_publies_et_seuil_sur_les_non_nulles(
    tmp_path: Path,
) -> None:
    """§ 2.1 d, Précisions : |D^M_AB| (18) **et** le nombre de différences non
    nulles (14) sont publiés ; l'énumération se décide sur 2^n_nonnulles ≤ 2^16
    (2^14), non sur 2^18 : la p est donc **exacte** (``n_draws`` absent), égale à
    l'énumération sur les 14 différences."""
    differences = [1, -1, 2, 1, 0, 3, -2, 1, 0, 2, 1, 0, -1, 2, 3, 0, 1, 2]
    assert len(differences) == 18 and differences.count(0) == 4
    resultat = monter(tmp_path, _docs_differences(differences), ("A", "B")).executer(
        vue_texte("cer")
    )
    rangs = analyse_de_rangs(resultat, "v", "cer", ("A", "B"))
    assert (rangs.n_documents(), rangs.n_nonzero(), rangs.n_draws()) == (18, 14, None)
    attendu = wilcoxon_exact([Fraction(d, LONGUEUR) for d in differences])
    assert rangs.p() == pytest.approx(attendu, abs=1e-12)


def test_wilcoxon__plus_de_min_support(tmp_path: Path) -> None:
    """§ 2.1 d, Précisions : ``MIN_SUPPORT`` (6) est supprimé : quatre documents
    suffisent à calculer le Wilcoxon (p exacte 2/2⁴ = 0,125) ; le diagnostic n₀
    dit seulement qu'aucun rejet n'est possible."""
    resultat = monter(tmp_path, _docs_differences([1, 2, 1, 3]), ("A", "B")).executer(
        vue_texte("cer")
    )
    rangs = analyse_de_rangs(resultat, "v", "cer", ("A", "B"))
    assert rangs.p() == pytest.approx(0.125) and rangs.motif() == ""


def test_wilcoxon__tire_par_permutation_method_n_resamples_b_random_state_seed(
    tmp_path: Path,
) -> None:
    """§ 2.1 d, Précisions : plus de 16 différences non nulles : ``PermutationMethod(
    n_resamples=B, random_state=seed)``, B = 9 999. L'oracle est l'appel de scipy
    lui-même, la p publiée lui est égale ; ``n_draws`` et ``seed`` sont publiés.
    Le contrat écrit ``random_state`` : scipy 1.18 accepte aussi ``rng``, qui
    tire un autre flux (question remontée)."""
    differences = [1, -1, 2, 1, 3, -2, 1, 2, 1, -1, 2, 3, 1, 2, 4, 1, -3, 2, 1, 2]
    assert 2 ** len(differences) > 2**16
    resultat = monter(tmp_path, _docs_differences(differences), ("A", "B")).executer(
        vue_texte("cer"), tout_declarer=MM, graine=7
    )
    attendu = stats.wilcoxon(
        np.array(differences) / LONGUEUR,
        zero_method="wilcox",
        method=stats.PermutationMethod(n_resamples=9999, random_state=7),
    ).pvalue
    rangs = analyse_de_rangs(resultat, "v", "cer", ("A", "B"))
    assert (rangs.n_draws(), rangs.graine()) == (9999, 7)
    assert rangs.p() == float(attendu)
