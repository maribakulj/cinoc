"""Tranche I · les tests de ``metriques_stats/test_ms_statistics.py`` que
``CONTRATS.md`` § 4.2 reformule (« Autres reformulations (tranches I et 3) »).

Ils sont importés de la contre-expertise (commit ``04a1c17b``) avec l'**attendu
reformulé** du contrat ; les constructions de corpus (Simpson, B = A + 1 erreur,
échec non aléatoire) sont celles de l'original, portées sur ``Banc``. Les
originaux ne sont **pas** dans l'arbre (``test_ms_statistics.py`` n'en garde que
le test de la tranche 1b) : rien n'est donc modifié ni inversé ici.

Correspondance (original ``st::`` → ici) :

- ``test_omnibus__meme_sens_que_le_cer_micro_affiche`` →
  ``test_c05_meme_sens_que_le_cer_micro_affiche`` ;
- ``test_omnibus__p_du_ratio_micro_par_permutation_appariee`` →
  ``test_c05_p_du_ratio_micro_par_permutation_appariee`` ;
- ``test_intervalles__ic_apparie_sur_la_difference_micro`` →
  ``test_c06_ic_apparie_sur_la_difference_micro`` ;
- ``test_intervalles__meme_documents_que_le_test`` →
  ``test_c06_meme_documents_que_le_test`` ;
- ``test_bootstrap__grappes_documentaires_declarables`` (C09) → dans
  ``test_i_grappes.py`` : ``test_sf_micro__deux_groupements_deux_resultats``,
  ``test_sf_micro__l_unite_sans_grappe_est_le_document``,
  ``test_sf__singletons_egalent_sf_par_document_bit_a_bit``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.adversarial._contrat import comparaison, paire
from tests.adversarial.inference._inference import (
    ALPHA,
    MM,
    Doc,
    Hyp,
    analyse_de_rangs,
    doc_texte,
    enregistrement,
    intervalles_marginaux,
    monter,
    p_sf,
    vue_texte,
)
from tests.adversarial.metriques_stats.ms_support import aggregate

pytestmark = pytest.mark.tranche("I")

PAIRE = ("A", "B")


def _simpson() -> list[Doc]:
    """A parfait sur 12 petites pages (20 car.) et 400 erreurs sur une grosse
    (2 000 car.) ; B : 2 erreurs par petite page, grosse parfaite."""
    return [doc_texte(i, 20, A=0, B=2) for i in range(12)] + [
        doc_texte(12, 2000, A=400, B=0)
    ]


def test_c05_meme_sens_que_le_cer_micro_affiche(tmp_path: Path) -> None:
    """Reformulation de ``st::…meme_sens…`` (§ 4.2, C05) : « le test SF du Δ micro
    du CER va dans le sens du Δ micro **ou n'est pas significatif (p = 1)**. Le
    Wilcoxon n'est publié que comme analyse de rangs. » Simpson : A = 400/2 240 >
    B = 24/2 240 ; la grosse page décide : SF rend p = 1 (une moitié des échanges
    retourne le signe de la grosse page), jamais un verdict contraire au chiffre
    affiché. Le Wilcoxon, lui, voit douze pages où A est meilleur : il ne peut
    s'afficher que comme analyse de rangs nommée comme telle, pas comme test du
    micro."""
    docs = _simpson()
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM
    )
    assert aggregate(resultat, "A", "cer").value == pytest.approx(400 / 2240)
    assert aggregate(resultat, "B", "cer").value == pytest.approx(24 / 2240)
    e = [float(d.err["A"] - d.err["B"]) for d in docs]  # type: ignore[operator]
    assert p_sf(e) == pytest.approx(1.0)
    sf = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    assert sf.p() == pytest.approx(1.0) and not sf.rejetee()
    rangs = analyse_de_rangs(resultat, "v", "cer", PAIRE)
    assert rangs.genre == "rank_analyses" and rangs.test() == "wilcoxon"


def test_c05_p_du_ratio_micro_par_permutation_appariee(tmp_path: Path) -> None:
    """Reformulation de ``st::…p_du_ratio_micro…`` (§ 4.2, C05) : « la p de SF du Δ
    micro est égale au changement de signe exact (1,0) ; elle est corrigée par
    Holm **seulement si la comparaison est déclarée**. » Mêmes treize pages ;
    oracle : les 2^13 échanges énumérés (p = 1,0). Non déclarée (ligne demandée
    par ``analyses="toutes"`` : hypothèse du test) : p brute, ``exploratory``,
    aucune p corrigée. Déclarée (m = 1) : p corrigée 1,0."""
    docs = _simpson()
    e = [float(d.err["A"] - d.err["B"]) for d in docs]  # type: ignore[operator]
    assert p_sf(e) == pytest.approx(1.0)
    non_declaree = enregistrement(
        monter(tmp_path / "a", docs, PAIRE).executer(vue_texte("cer")),
        "v",
        "cer",
        "micro",
        *PAIRE,
    )
    assert non_declaree.p() == pytest.approx(1.0)
    assert non_declaree.p_holm() is None and non_declaree.exploratoire()
    declaree = enregistrement(
        monter(tmp_path / "b", docs, PAIRE).executer(
            vue_texte("cer"),
            hypotheses=[Hyp(metric="cer", estimand="micro", a="A", b="B")],
        ),
        "v",
        "cer",
        "micro",
        *PAIRE,
    )
    assert declaree.p() == pytest.approx(1.0)
    assert declaree.p_holm() == pytest.approx(1.0)


def test_c06_ic_apparie_sur_la_difference_micro(tmp_path: Path) -> None:
    """Reformulation de ``st::…ic_apparie…`` (§ 4.2, C06) : « l'IC du Δ micro du CER
    par inversion de SF **exclut 0** (Δ constant de 0,01). » Trente pages de
    difficulté très variable (``(i·37) mod 60`` erreurs sur 100 caractères) ; B fait
    **exactement une erreur de plus** que A sur chacune : Δ micro constant de
    0,01 en valeur absolue. SF tire ses échanges (n = 30 > 16) ; p et IC par
    inversion excluent 0 et contiennent le Δ constant, A − B = −0,01 (§ 2.1 d,
    Précisions : Δ = A − B)."""
    docs = [doc_texte(i, 100, A=(i * 37) % 60, B=(i * 37) % 60 + 1) for i in range(30)]
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM
    )
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    assert rec.p() is not None and rec.p() <= ALPHA
    ic = rec.ic()
    assert ic is not None, "aucun IC publié (inversion de SF)"
    bas, haut = ic
    assert not (bas <= 0.0 <= haut), f"l'IC {ic} contient 0"
    assert bas - 1e-9 <= -0.01 <= haut + 1e-9, ic  # Δ = A − B = −0,01


def test_c06_meme_documents_que_le_test(tmp_path: Path) -> None:
    """Reformulation de ``st::…meme_documents…`` (§ 4.2, C06) : « l'IC du Δ porte
    sur D^μ_AB, les mêmes documents que le test ; aucun IC marginal n'est publié
    en 1.0. » A échoue sur la page difficile : D^μ_AB = les sept pages communes ;
    SF et son IC portent sur sept unités ; aucun pipeline ne porte d'IC marginal
    (qui se baserait sur ses propres 7 ou 8 pages)."""
    docs = [doc_texte(i, 100, A=5, B=4) for i in range(7)] + [
        doc_texte(7, 1000, A=None, B=500)
    ]
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM
    )
    communs = tuple(f"d{i:02d}" for i in range(7))
    ab = paire(comparaison(resultat, "v", "cer"), *PAIRE)
    assert tuple(ab.micro_documents) == communs
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    assert rec.n_units() == 7
    marginaux = intervalles_marginaux(resultat)
    assert not marginaux, f"IC marginal publié : {marginaux[0]}"
