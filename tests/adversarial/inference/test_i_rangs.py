"""Tranche I · A5, B5 : les analyses de rangs (``CONTRATS.md`` § 2.1 d, § 3 A5).

La permutation des rangs est une procédure **validée** (exacte) : Wilcoxon par
paire sur D^M_AB (``zero_method="wilcox"``, ``method=PermutationMethod``
**explicite**, jamais ``auto``), Friedman et Nemenyi sur D^M_F si k ≥ 3. Elle
est publiée comme « analyse de rangs par document », **distincte** des tests du
micro et du macro (B5). Rangs sur ``Fraction`` : les ex æquo exacts sont
préservés. Variance nulle → « non calculé », avec son motif.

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
    Doc,
    analyse_de_rangs,
    doc_texte,
    enregistrement,
    friedman_exact,
    friedman_scipy,
    monter,
    rangs_calcules,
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
    (10, 1, 0), (30, 5, 2), (30, 7, 4), (10, 2, 1), (50, 4, 9),
    (70, 10, 3), (70, 8, 15), (30, 6, 9), (70, 13, 20), (50, 7, 12),
]


def test_wilcoxon__les_ex_aequo_exacts_ne_sont_pas_casses_par_le_flottant(
    tmp_path: Path,
) -> None:
    """A5 : « ex æquo exacts préservés » (rangs sur ``Fraction``). Les dix
    différences valent exactement ±1/10 : tous les rangs sont égaux (5,5), la p
    ne dépend que du nombre de signes + (5 sur 10 : p = 1). En flottants, les
    différences se départagent en dernier chiffre et la même énumération rend
    0,3203 : Cinoc doit rendre 1,0."""
    docs = [
        doc_texte(i, n, A=a, B=b) for i, (n, a, b) in enumerate(EX_AEQUO_EXACTS)
    ]
    exact = [Fraction(a, n) - Fraction(b, n) for n, a, b in EX_AEQUO_EXACTS]
    flottant = np.array([a / n - b / n for n, a, b in EX_AEQUO_EXACTS])
    assert wilcoxon_exact(exact) == pytest.approx(1.0)
    assert stats.wilcoxon(
        flottant, zero_method="wilcox",
        method=stats.PermutationMethod(n_resamples=np.inf),
    ).pvalue == pytest.approx(0.3203125), "précondition : le flottant casse l'égalité"
    resultat = monter(tmp_path, docs, ("A", "B")).executer(vue_texte("cer"))
    assert analyse_de_rangs(resultat, "v", "cer", ("A", "B")).p() == pytest.approx(1.0)


def test_rangs__nommees_comme_telles_et_distinctes_du_micro_et_du_macro(
    tmp_path: Path,
) -> None:
    """B5 : l'analyse de rangs s'appelle « de rangs » (ni un test du micro, ni un
    test du macro) ; réciproquement, le résultat de SF d'un estimande ne porte
    jamais le nom d'un test de rangs."""
    resultat = monter(tmp_path, _docs_differences(DIFF_16), ("A", "B")).executer(
        vue_texte("cer")
    )
    rangs = analyse_de_rangs(resultat, "v", "cer", ("A", "B"))
    assert rangs.nom_de_rangs(), (
        f"payload {rangs.genre!r} : le Wilcoxon doit se publier comme une "
        "« analyse de rangs par document » (CONTRATS.md § 2.1 d, B5)"
    )
    for estimande in ("micro", "macro"):
        sf = enregistrement(resultat, "v", "cer", estimande, "A", "B")
        assert sf.test() not in ("wilcoxon", "friedman")
        assert not sf.nom_de_rangs()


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
    assert rangs_calcules(resultat2, "v", "cer") == {"wilcoxon"}
    docs3 = _trois(DIFF_7, [-d for d in DIFF_7[::-1]])
    resultat3 = monter(tmp_path / "trois", docs3, ("A", "B", "C")).executer(
        vue_texte("cer")
    )
    assert analyse_de_rangs(resultat3, "v", "cer", ("A", "B", "C")).test() == "friedman"
    for paire in (("A", "B"), ("A", "C"), ("B", "C")):
        assert analyse_de_rangs(resultat3, "v", "cer", paire).test() == "wilcoxon"


def test_friedman__p_exacte_ou_asymptotique_de_scipy(tmp_path: Path) -> None:
    """A5 (Q posée au mainteneur : la ligne « permutation des rangs — validée
    (exacte) » du § 2.1 d couvre-t-elle la p de Friedman, que ``scipy`` ne calcule
    qu'asymptotiquement ?). Le test **ne tranche pas** : la p publiée est soit
    l'énumération exacte des permutations de rangs dans chaque bloc, soit la p
    asymptotique de ``scipy.stats.friedmanchisquare`` ; elle n'est rien d'autre."""
    b = [1, 2, -1, 3, 2, 4]
    c = [2, -1, 3, 1, 4, -2]
    docs = _trois(b, c)
    resultat = monter(tmp_path, docs, ("A", "B", "C")).executer(vue_texte("cer"))
    p = analyse_de_rangs(resultat, "v", "cer", ("A", "B", "C")).p()
    colonnes = [
        [Fraction(d.err[nom], LONGUEUR) for d in docs]  # type: ignore[arg-type]
        for nom in ("A", "B", "C")
    ]
    lignes = [[colonnes[j][i] for j in range(3)] for i in range(len(docs))]
    exact = friedman_exact(lignes)
    asymptotique = friedman_scipy([[float(x) for x in col] for col in colonnes])
    assert p is not None
    assert min(abs(p - exact), abs(p - asymptotique)) < 1e-9, (p, exact, asymptotique)


def test_wilcoxon__variance_nulle_est_non_calculee_avec_son_motif(
    tmp_path: Path,
) -> None:
    """A5, ``k1_rangs_ex_aequo`` (2) : deux pipelines aux sorties **identiques**
    gardés dans la spec : leur Wilcoxon est « non calculé », avec un motif, et
    ne rend ni p ni erreur ; le Wilcoxon des autres paires est calculé."""
    docs = [
        doc_texte(i, LONGUEUR, A=4 + d, A2=4 + d, B=4)
        for i, d in enumerate(DIFF_7)
    ]
    resultat = monter(tmp_path, docs, ("A", "A2", "B")).executer(vue_texte("cer"))
    identiques = analyse_de_rangs(resultat, "v", "cer", ("A", "A2"))
    assert identiques.p() is None and identiques.motif() != "", identiques.noeud
    autre = analyse_de_rangs(resultat, "v", "cer", ("A", "B"))
    assert autre.p() is not None


def test_friedman__pipelines_tous_identiques_non_calcule(tmp_path: Path) -> None:
    """A5, ``k1_rangs_ex_aequo`` (2) : trois pipelines identiques : Friedman
    indéfini → « non calculé », avec son motif, sans p."""
    docs = [doc_texte(i, LONGUEUR, A=4 + d, A2=4 + d, A3=4 + d)
            for i, d in enumerate(DIFF_7)]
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
    assert analyse_de_rangs(resultat, "v", "cer", ("A", "B")).unites() == 10
    assert analyse_de_rangs(resultat, "v", "cer", ("A", "B", "C")).unites() == 9
