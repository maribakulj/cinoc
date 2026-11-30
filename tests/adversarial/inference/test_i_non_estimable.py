"""Tranche I · A3, B2, B9 : « inférence non estimable » (``CONTRATS.md`` § 2.1 d).

Pour les familles à **dénominateur d'hypothèse** (F1, MER, cMER, exactitudes au
micro ; précisions, ``unanchored_trigrams``, ``air``, τ), aucune procédure n'est
validée (B9c) : le Δ micro est publié comme **point**, l'inférence comme
« **non estimable** » avec son motif. Bootstrap percentile, bootstrap-t et PS ne
sont **jamais** publiés (B2) ; aucun IC marginal n'est publié (R4 : aucune
procédure validée). Ce qui reste en recherche (§ 6.3, R1-R5) n'est jamais
exigé comme confirmatoire : ces tests n'exigent que l'**absence** de p, d'IC et
de verdict, et la présence du Δ ponctuel.

Scénarios : ``k1_permutation_ratio_niveau.py`` / ``r2_r4_inversion_bootstrap.py``
(F1, A sur-prédit, B parfait une fois sur trois : R_A = R_B = 0,5),
``r4_levier_echappatoire.py`` / ``d1_d3_options.py`` (1) (B pire par invention).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.adversarial._contrat import comparaison, paire
from tests.adversarial.inference._inference import (
    MOT_BOOTSTRAP,
    DocNer,
    doc_texte,
    enregistrement,
    enregistrements,
    intervalles_marginaux,
    monter,
    monter_ner,
    p_sf,
    tous_les_resultats,
    vue_entites,
    vue_texte,
)

pytestmark = pytest.mark.tranche("I")

PAIRE = ("A", "B")


def _scenario_f1(n: int = 12) -> list[DocNer]:
    """Chaque document a 2 entités de référence. A les retrouve et en invente 4
    (tp 2, fp 4, fn 0) ; B est parfait un document sur trois, muet sinon (F1 micro
    des deux : 0,5 sur 12 documents)."""
    return [
        DocNer(
            id=f"d{i:02d}",
            n_ref=2,
            sorties={"A": (2, 4), "B": (2, 0) if i % 3 == 0 else (0, 0)},
        )
        for i in range(n)
    ]


@pytest.mark.parametrize("n", [5, 12, 30])
def test_f1_micro__non_estimable_avec_son_motif_et_le_point_publie(
    tmp_path: Path, n: int
) -> None:
    """A3 (``k1_permutation_ratio_niveau``, ``r2_r4_inversion_bootstrap``,
    ``r3_ps_niveau_scenarios``, ``r3_ba_n_min_scenarios`` : R_A = R_B = 0,5 pour
    n = 12) : l'échange par document ne teste pas « R_A = R_B » quand les
    dénominateurs diffèrent (taux de rejet mesuré 0,3 à 0,5 pour la permutation,
    jusqu'à 0,096 pour BA). Aucune procédure n'est validée, **quel que soit n** :
    le Δ micro du F1 est « inférence non estimable », avec un motif, **sans p ni
    IC**, et le Δ ponctuel reste publié par le support apparié (F1 de A = 0,5 ;
    F1 de B = 2tp/(2tp + fn))."""
    resultat = monter_ner(tmp_path, _scenario_f1(n), PAIRE).executer(
        vue_entites("ner_f1")
    )
    rec = enregistrement(resultat, "v", "ner_f1", "micro", *PAIRE)
    assert rec.non_estimable(), f"statut {rec.statut()!r}, motif {rec.motif()!r}"
    assert rec.motif() != "" or rec.statut() != ""
    assert rec.p() is None and rec.ic() is None
    assert not rec.confirmatoire()
    parfaits = len([i for i in range(n) if i % 3 == 0])
    tp_b, fn_b = 2 * parfaits, 2 * (n - parfaits)
    ab = paire(comparaison(resultat, "v", "ner_f1"), *PAIRE)
    f1_b = 2 * tp_b / (2 * tp_b + fn_b)
    assert dict(ab.micro) == pytest.approx({"A": 0.5, "B": f1_b})


@pytest.mark.parametrize(
    "metrique", ["mer", "cmer", "char_accuracy", "unanchored_trigrams"]
)
def test_micro__les_familles_a_denominateur_d_hypothese_sont_non_estimables(
    tmp_path: Path, metrique: str
) -> None:
    """A3, tableau § 2.1 d : MER, cMER, exactitudes, ``unanchored_trigrams`` ont un
    dénominateur d'hypothèse (ou une finalisation non linéaire) : Δ micro « non
    estimable » ; aucune p, aucun IC, aucun statut confirmatoire."""
    docs = [doc_texte(i, 80, A=3 + i % 4, B=2 + i % 3) for i in range(9)]
    resultat = monter(tmp_path, docs, PAIRE).executer(vue_texte(metrique))
    rec = enregistrement(resultat, "v", metrique, "micro", *PAIRE)
    assert rec.non_estimable(), f"statut {rec.statut()!r}, motif {rec.motif()!r}"
    assert rec.p() is None and rec.ic() is None and not rec.confirmatoire()


def test_macro__exactitude_estimable_par_sf_et_precision_sans_macro(
    tmp_path: Path,
) -> None:
    """A3, tableau § 2.1 d : l'exactitude a un macro estimable par SF (statistique
    linéaire des différences de scalaires, fixé par la référence : d_d = acc_A −
    acc_B = (e_B − e_A)/n) ; ``unanchored_trigrams`` (précision) n'a **pas** de
    macro : aucun résultat d'inférence du macro."""
    docs = [doc_texte(i, 80, A=3 + i % 4, B=2 + i % 3) for i in range(9)]
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("char_accuracy", "unanchored_trigrams")
    )
    d = [(x.err["B"] - x.err["A"]) / x.n for x in docs]  # type: ignore[operator]
    rec = enregistrement(resultat, "v", "char_accuracy", "macro", *PAIRE)
    assert rec.p() == pytest.approx(p_sf(d), abs=1e-12)
    for e in enregistrements(resultat, "v", "unanchored_trigrams"):
        assert e.noeud.get("estimand") != "macro" and "macro" not in e.chemin, (
            "unanchored_trigrams n'a pas de macro : aucune inférence du macro"
        )


def _levier(supplement: int) -> list[DocNer]:
    """40 documents de 5 entités de référence (``r4_levier_echappatoire``) : A
    (tp 4 ± 1, fp 1) ; B (tp 3 ± 1, fp 2), plus ``supplement`` fp inventés par B
    sur un seul document. tp + fn = 5 partout, donc Kish(réf) = 40 pour tous."""
    docs = []
    for i in range(40):
        decalage = (-1, 0, 1)[i % 3]
        docs.append(
            DocNer(
                id=f"d{i:02d}",
                n_ref=5,
                sorties={
                    "A": (4 + decalage, 1),
                    "B": (3 + decalage, 2 + (supplement if i == 0 else 0)),
                },
            )
        )
    return docs


@pytest.mark.parametrize("supplement", [0, 400])
def test_pire_par_invention_ne_change_pas_la_nature_du_resultat(
    tmp_path: Path, supplement: int
) -> None:
    """A3, B9a, D3 (``r4_levier_echappatoire``, ``d1_d3_options`` (1)) : un
    pipeline qui invente massivement (+400 fp sur un document : Kish(dénominateur)
    ≈ 4, contre 40 sinon) n'échappe pas au verdict en étant **pire** : le
    diagnostic de levier est calculé sur la **référence** (tp + fn = 5 partout),
    donc n_eff_réf = 40 dans les deux cas, et le Δ macro du F1 (SF, estimable)
    est publié avec une p dans les deux cas. Le Δ micro reste non estimable."""
    resultat = monter_ner(tmp_path, _levier(supplement), PAIRE).executer(
        vue_entites("ner_f1")
    )
    micro = enregistrement(resultat, "v", "ner_f1", "micro", *PAIRE)
    macro = enregistrement(resultat, "v", "ner_f1", "macro", *PAIRE)
    assert micro.non_estimable()
    assert micro.n_eff_ref() == pytest.approx(40.0)
    assert not macro.non_estimable() and macro.p() is not None


def test_les_procedures_non_validees_ne_sont_jamais_publiees(tmp_path: Path) -> None:
    """B2, R4 : ni bootstrap percentile, ni bootstrap-t, ni PS n'est publié en
    1.0 (non validés), et aucun IC **marginal** d'un pipeline (aucune procédure
    validée, § 6.3) : le ``RunResult`` ne porte aucun intervalle par pipeline et
    aucun nom de procédure de rééchantillonnage."""
    docs = [doc_texte(i, 100, A=3 + i % 5, B=2 + i % 4) for i in range(10)]
    resultat = monter(tmp_path, docs, PAIRE).executer(vue_texte("cer", "mer"))
    marginaux = intervalles_marginaux(resultat)
    assert not marginaux, f"IC marginal publié : {marginaux[0]}"
    for _vue, e in tous_les_resultats(resultat):
        for cle in ("method", "procedure", "test", "estimator"):
            assert not MOT_BOOTSTRAP.search(str(e.noeud.get(cle, ""))), e.noeud


def test_banc_d_entites__le_scenario_est_celui_de_la_revue(tmp_path: Path) -> None:
    """Contrôle du scénario F1 (vert dès aujourd'hui, sans inférence) : les
    comptes sont ceux de la revue, le F1 micro de A et de B vaut 0,5."""
    banc = monter_ner(tmp_path, _scenario_f1(), PAIRE)
    resultat = banc.executer(vue_entites("ner_f1"))
    ab = paire(comparaison(resultat, "v", "ner_f1"), *PAIRE)
    assert dict(ab.micro) == pytest.approx({"A": 0.5, "B": 0.5})
