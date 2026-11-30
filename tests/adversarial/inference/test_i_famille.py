"""Tranche I · A9, B4 : la famille de Holm est celle que la spec **déclare**
(``CONTRATS.md`` § 2.1 d « Familles déclarées », § 3 A9, § 6.1 B4, § 6.2 Q1).

- la spec déclare, **avant l'expérience**, ses hypothèses principales et
  secondaires, chacune (vue, métrique, estimande, paire de pipelines) ;
- Holm s'applique à cette famille ; sa taille m et ses membres ne dépendent
  **pas des résultats** ; un test non calculable (variance nulle, non estimable)
  y garde sa place, avec p = 1 ;
- toute autre comparaison est descriptive ou **exploratoire** (p brute, jamais
  « significatif ») ; sans déclaration, aucune inférence confirmatoire, aucune
  p corrigée : la famille exhaustive (720 tests sur ``dresden.yaml``) n'est
  jamais un défaut confirmatoire ;
- chaque famille déclarée est publiée avec son m et son n₀ requis,
  ⌈1 + log₂(m/α)⌉ ; un rejet est possible ssi max n₀ ≥ n₀ requis (« m ≤ 25 pour
  n₀ = 10 »).

**Forme** (§ 2.1 d, Précisions tranche I) : ``EvaluationSpec.hypotheses`` =
``InferenceFamilies(primary, secondary, seed)`` ; **Q1 rendue : deux familles**,
principale et secondaire, chacune corrigée par Holm au niveau α ; ``p_holm``
n'existe que pour une ligne ``confirmatory`` (dans une famille déclarée) ;
``families`` publie ``role``, ``m``, ``n0_required``, ``members``. Aucune ligne
hors famille n'est calculée par défaut : celles que l'utilisateur demande
(``analyses``) sont ``exploratory``.

Oracles : SF énuméré (``p_sf``), Holm écrit à la main (``holm``), n₀ requis
(``n0_requis``). Revue portée : ``r4_sf_holm_dresden.py``,
``k1_rangs_ex_aequo.py`` (cas 2).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests.adversarial.inference._inference import (
    ALPHA,
    PROFIL_RUN,
    Doc,
    Hyp,
    Ligne,
    _dicts,
    charges,
    doc_texte,
    enregistrement,
    famille_publiee,
    holm,
    membres_publies,
    monter,
    n0_requis,
    p_sf,
    toutes_les_lignes,
    vue_texte,
)

pytestmark = pytest.mark.tranche("I")

TROIS = ("A", "B", "C")


def _e(docs: list[Doc], a: str, b: str) -> list[float]:
    return [float(d.err[a] - d.err[b]) for d in docs]  # type: ignore[operator]


#: A pire que B dans les huit documents (p = 2/256), C mêlé à A. Les longueurs
#: diffèrent : le micro et le macro n'ont pas les mêmes p.
LONGUEURS_8 = (100, 80, 120, 60, 140, 90, 110, 70)
DOCS_8 = [
    doc_texte(i, longueur, A=3 + ea, B=3, C=3 + ec)
    for i, (longueur, ea, ec) in enumerate(
        zip(
            LONGUEURS_8,
            (4, 6, 5, 7, 3, 8, 5, 6),
            (2, -2, 3, -1, 4, -3, 1, 0),
            strict=True,
        )
    )
]
H_AB = Hyp(metric="cer", estimand="micro", a="A", b="B")
H_AC = Hyp(metric="cer", estimand="micro", a="A", b="C")


# --------------------------------------------------------------------------
# Sans déclaration : aucune inférence confirmatoire, aucune p corrigée
# --------------------------------------------------------------------------


def test_sans_declaration__aucune_p_corrigee_et_rien_de_confirmatoire(
    tmp_path: Path,
) -> None:
    """B4 : « sans déclaration, aucune inférence confirmatoire n'est publiée ».
    Holm ne corrige que la famille déclarée : une p corrigée publiée sans famille
    déclarée est une famille exhaustive par défaut (aujourd'hui : ``p_holm`` du
    payload ``inference``, sur « les tests calculés du run »). Aucun nœud de
    aucun payload ne porte de ``p_holm``, aucune ligne n'est ``confirmatory``."""
    resultat = monter(tmp_path, DOCS_8, TROIS).executer(vue_texte("cer"))
    corrigees = [
        (brut.get("kind"), noeud.get("metric"))
        for _vue, brut in charges(resultat)
        for noeud in _dicts(brut)
        if noeud.get("p_holm") is not None
    ]
    assert not corrigees, (
        "p corrigée publiée sans famille déclarée (CONTRATS.md B4, A9) : "
        f"{corrigees[:3]}"
    )
    lignes = [
        Ligne(vue, "paired_inference", n)
        for vue, brut in charges(resultat)
        if brut.get("kind") == "paired_inference"
        for n in _dicts(brut)
        if {"estimand", "pair"} <= set(n)
    ]
    assert not [x for x in lignes if x.confirmatoire() or x.famille() is not None]


def test_aucun_verdict_significatif_dans_le_runresult(tmp_path: Path) -> None:
    """Rév. 7, § 2.1 d : « aucun libellé significatif / significant / significative
    ne sert de verdict » et les booléens ``significant`` ne sont plus publiés.
    **Vert dès aujourd'hui** (tranche 1b l'a établi) : la tranche I ne doit pas le
    défaire en publiant ses p."""
    resultat = monter(tmp_path, DOCS_8, TROIS).executer(vue_texte("cer"))
    brut = json.dumps(resultat.model_dump(mode="json"), ensure_ascii=False)
    assert '"significant"' not in brut and "significatif" not in brut.lower()


# --------------------------------------------------------------------------
# Famille déclarée : Holm, m, n₀, place gardée
# --------------------------------------------------------------------------


def test_famille_declaree__holm_ecrit_a_la_main(
    tmp_path: Path,
) -> None:
    """A9 : deux hypothèses déclarées ((A, B) et (A, C), micro du CER) parmi les
    trois paires : leurs p corrigées sont celles de Holm sur **ces deux** p (SF
    énuméré, Holm à la main), toutes deux ``confirmatory`` de la famille
    principale."""
    resultat = monter(tmp_path, DOCS_8, TROIS).executer(
        vue_texte("cer"), hypotheses=[H_AB, H_AC]
    )
    p1, p2 = p_sf(_e(DOCS_8, "A", "B")), p_sf(_e(DOCS_8, "A", "C"))
    attendu = holm([p1, p2])
    assert attendu[0] != p1 or attendu[1] != p2, "précondition : Holm corrige"
    ab = enregistrement(resultat, "v", "cer", "micro", "A", "B")
    ac = enregistrement(resultat, "v", "cer", "micro", "A", "C")
    assert ab.p() == pytest.approx(p1, abs=1e-12) and ac.p() == pytest.approx(p2)
    assert ab.p_holm() == pytest.approx(attendu[0], abs=1e-12)
    assert ac.p_holm() == pytest.approx(attendu[1], abs=1e-12)
    assert ab.famille() == ac.famille() == "primary" and ab.confirmatoire()


def test_hors_famille__ligne_exploratoire_seulement_si_demandee(tmp_path: Path) -> None:
    """§ 2.1 d, Précisions : « les lignes exploratoires sont celles des
    comparaisons hors famille que l'utilisateur demande (``analyses``) ; aucune
    n'est calculée par défaut hors famille ». Une seule hypothèse déclarée
    ((A, B), micro) : en mode par défaut (``analyses=None``), la seule ligne est la
    sienne. Avec ``analyses="toutes"``, (B, C) est ajoutée : ``exploratory``,
    p brute (SF énuméré), sans ``p_holm``, hors famille. **Hypothèse du test** :
    ``"toutes"`` demande les comparaisons hors famille (question remontée)."""
    defaut = monter(tmp_path / "a", DOCS_8, TROIS).executer(
        vue_texte("cer"), hypotheses=[H_AB], analyses=None
    )
    paires = {tuple(x.noeud["pair"]) for x in toutes_les_lignes(defaut)}
    assert paires == {("A", "B")}, paires
    demandee = monter(tmp_path / "b", DOCS_8, TROIS).executer(
        vue_texte("cer"), hypotheses=[H_AB]
    )
    bc = enregistrement(demandee, "v", "cer", "micro", "B", "C")
    assert bc.p() == pytest.approx(p_sf(_e(DOCS_8, "B", "C")), abs=1e-12)
    assert bc.exploratoire() and bc.famille() is None and bc.p_holm() is None
    ab = enregistrement(demandee, "v", "cer", "micro", "A", "B")
    assert ab.confirmatoire() and ab.famille() == "primary"


def test_famille_declaree__publiee_avec_son_m_et_son_n0(tmp_path: Path) -> None:
    """§ 2.1 d : « chaque famille déclarée est publiée avec son m et le n₀
    requis, ⌈1 + log₂(m/α)⌉ ». Trois hypothèses → m = 3, n₀ = 7."""
    hypotheses = [H_AB, H_AC, Hyp(metric="cer", estimand="macro", a="A", b="B")]
    resultat = monter(tmp_path, DOCS_8, TROIS).executer(
        vue_texte("cer"), hypotheses=hypotheses
    )
    assert n0_requis(3) == 7
    assert famille_publiee(resultat, "primary") == (3, 7)
    assert len(membres_publies(resultat, "primary")) == 3


def test_famille_declaree__un_test_a_variance_nulle_garde_sa_place(
    tmp_path: Path,
) -> None:
    """A9, ``k1_rangs_ex_aequo`` (2) : C identique à A (aucune différence :
    variance nulle). L'hypothèse (A, C) reste dans la famille (m = 2) avec p = 1
    et la p corrigée de (A, B) est celle de Holm sur (p₁, 1) : min(1, 2·p₁)."""
    docs = [
        doc_texte(i, 100, A=d.err["A"], B=d.err["B"], C=d.err["A"])  # type: ignore[arg-type]
        for i, d in enumerate(DOCS_8)
    ]
    resultat = monter(tmp_path, docs, TROIS).executer(
        vue_texte("cer"), hypotheses=[H_AB, H_AC]
    )
    p1 = p_sf(_e(docs, "A", "B"))
    ab = enregistrement(resultat, "v", "cer", "micro", "A", "B")
    ac = enregistrement(resultat, "v", "cer", "micro", "A", "C")
    assert famille_publiee(resultat, "primary")[0] == 2
    assert ab.p_holm() == pytest.approx(min(1.0, 2 * p1), abs=1e-12)
    assert ac.p_holm() == pytest.approx(1.0)


def test_famille_declaree__hypothese_non_estimable_garde_sa_place(
    tmp_path: Path,
) -> None:
    """A9, B9c : (A, B) en MER (dénominateur d'hypothèse) est « non estimable » :
    elle est dans la famille (m = 2), avec p = 1 pour Holm, sa ligne est
    ``not_estimable`` (donc ni ``p`` ni ``p_holm``) ; la p corrigée du CER est
    celle de Holm sur (p_cer, 1). R1 reste en recherche : rien n'est exigé comme
    confirmatoire."""
    hyp_mer = Hyp(metric="mer", estimand="micro", a="A", b="B")
    resultat = monter(tmp_path, DOCS_8, ("A", "B")).executer(
        vue_texte("cer", "mer"), hypotheses=[H_AB, hyp_mer]
    )
    p_cer = p_sf(_e(DOCS_8, "A", "B"))
    cer = enregistrement(resultat, "v", "cer", "micro", "A", "B")
    mer = enregistrement(resultat, "v", "mer", "micro", "A", "B")
    assert mer.non_estimable() and not mer.confirmatoire()
    assert mer.p() is None and mer.p_holm() is None and mer.motif() != ""
    assert famille_publiee(resultat, "primary")[0] == 2
    assert cer.p_holm() == pytest.approx(min(1.0, 2 * p_cer), abs=1e-12)


@settings(PROFIL_RUN, max_examples=12)
@given(
    st.lists(st.integers(0, 6), min_size=8, max_size=8),
    st.lists(st.integers(0, 6), min_size=8, max_size=8),
    st.booleans(),
)
def test_famille__taille_et_membres_independants_des_resultats(
    tmp_path_factory: pytest.TempPathFactory,
    erreurs_b: list[int],
    erreurs_c: list[int],
    c_copie_de_a: bool,
) -> None:
    """A9 (P) : quels que soient les résultats (égalités, variance nulle,
    différences de tous signes), la famille déclarée de trois hypothèses publie
    m = 3 pour chacun de ses membres, et chacun porte une p corrigée : aucun n'est
    retiré parce qu'il est incalculable (aujourd'hui : ``family_size =
    len(calculés)``, 0 pour un test non calculé)."""
    a = [3, 5, 2, 6, 4, 1, 5, 3]
    docs = [
        doc_texte(
            i,
            60,
            A=a[i],
            B=erreurs_b[i],
            C=a[i] if c_copie_de_a else erreurs_c[i],
        )
        for i in range(8)
    ]
    racine = tmp_path_factory.mktemp("famille")
    hypotheses = [
        Hyp(metric="cer", estimand="micro", a="A", b="B"),
        Hyp(metric="cer", estimand="micro", a="A", b="C"),
        Hyp(metric="cer", estimand="micro", a="B", b="C"),
    ]
    resultat = monter(racine, docs, TROIS).executer(
        vue_texte("cer"), hypotheses=hypotheses
    )
    for h in hypotheses:
        rec = enregistrement(resultat, "v", "cer", h.estimand, h.a, h.b)
        assert rec.famille() == "primary", (h, rec.noeud)
        assert rec.p_holm() is not None, (h, rec.noeud)
    assert famille_publiee(resultat, "primary")[0] == 3
    assert len(membres_publies(resultat, "primary")) == 3


# --------------------------------------------------------------------------
# « Aucun rejet possible » : m ≤ 25 pour n₀ = 10 (r4_sf_holm_dresden)
# --------------------------------------------------------------------------

METRIQUES = ("cer", "cer_diplo", "wer")
PAIRES = (("A", "B"), ("A", "C"), ("A", "D"), ("B", "C"), ("B", "D"), ("C", "D"))


def _dresden_like() -> tuple[list[Doc], list[Hyp]]:
    """Dix documents, quatre pipelines ; A est pire que B dans **les dix** (p =
    2^(1 − 10)), C et D sont mêlés. 36 hypothèses candidates, la meilleure d'abord."""
    rng = np.random.default_rng(3)
    docs = [
        doc_texte(
            i,
            100,
            A=10 + i,
            B=3,
            C=int(rng.integers(0, 20)),
            D=int(rng.integers(0, 20)),
        )
        for i in range(10)
    ]
    hypotheses = [
        Hyp(metric=m, estimand=e, a=a, b=b)
        for m in METRIQUES
        for e in ("micro", "macro")
        for a, b in PAIRES
    ]
    assert hypotheses[0] == Hyp(metric="cer", estimand="micro", a="A", b="B")
    return docs, hypotheses


def test_famille_de_25_hypotheses_sur_10_unites__un_rejet_est_possible(
    tmp_path: Path,
) -> None:
    """§ 2.1 d : avec 10 unités, un rejet n'est possible que si la famille vérifie
    m ≤ α·2^(n₀−1), soit m ≤ 25 (25·2^(1−10) = 0,0488 < α). m = 25 : famille
    publiée (25, n₀ requis 10) ; (A, B) pire dans les dix documents est
    **rejetée** (p corrigée 25·2/1024 < α)."""
    docs, hypotheses = _dresden_like()
    resultat = monter(tmp_path, docs, ("A", "B", "C", "D")).executer(
        vue_texte(*METRIQUES), hypotheses=hypotheses[:25]
    )
    assert famille_publiee(resultat, "primary") == (25, 10)
    meilleure = enregistrement(resultat, "v", "cer", "micro", "A", "B")
    assert meilleure.p() == pytest.approx(2.0 ** (1 - 10))
    assert meilleure.p_holm() == pytest.approx(25 * 2.0 ** (1 - 10))
    assert meilleure.p_holm() < ALPHA  # type: ignore[operator]
    assert meilleure.rejetee() and meilleure.n_informative() >= 10


def test_famille_de_26_hypotheses_sur_10_unites__aucun_rejet_possible(
    tmp_path: Path,
) -> None:
    """§ 2.1 d, A3 (``r4_sf_holm_dresden``) : une hypothèse de plus (m = 26 :
    26·2^(1−10) = 0,0508 > α) et plus aucun rejet n'est possible avec 10 unités :
    n₀ requis = ⌈1 + log₂(26/α)⌉ = 11 > 10. Le résultat le dit (« aucun rejet
    possible dans la famille » : ``n_informative`` (10) < ``n0_required`` (11)) et
    la meilleure hypothèse, pourtant pire dans les dix documents, n'est **pas**
    rejetée (p corrigée > α)."""
    docs, hypotheses = _dresden_like()
    resultat = monter(tmp_path, docs, ("A", "B", "C", "D")).executer(
        vue_texte(*METRIQUES), hypotheses=hypotheses[:26]
    )
    assert famille_publiee(resultat, "primary") == (26, 11)
    meilleure = enregistrement(resultat, "v", "cer", "micro", "A", "B")
    assert meilleure.p_holm() == pytest.approx(26 * 2.0 ** (1 - 10))
    assert meilleure.p_holm() > ALPHA  # type: ignore[operator]
    assert not meilleure.rejetee() and meilleure.confirmatoire()
    assert meilleure.n_informative() == 10 < 11  # aucun rejet possible


# --------------------------------------------------------------------------
# Q1 rendue : deux familles, chacune corrigée par Holm
# --------------------------------------------------------------------------


def test_deux_familles__principales_et_secondaires_corrigees_separement(
    tmp_path: Path,
) -> None:
    """**Q1 rendue** (§ 2.1 d, Précisions) : deux familles, principale et
    secondaire, chacune corrigée par Holm au niveau α ; les secondaires sont
    publiées comme telles ; pas de procédure hiérarchique. Deux principales
    ((A, B) micro et macro) et trois secondaires : Holm sur (p₁, p₂) d'un côté,
    sur (p₃, p₄, p₅) de l'autre — pas sur les cinq. ``families`` publie les deux
    (m = 2 et m = 3, n₀ requis 7 et 7) ; chaque ligne porte sa ``family``."""
    principales = [
        Hyp(metric="cer", estimand="micro", a="A", b="B"),
        Hyp(metric="cer", estimand="macro", a="A", b="B"),
    ]
    secondaires = [
        Hyp(metric="cer", estimand="micro", a="A", b="C", role="secondary"),
        Hyp(metric="cer", estimand="macro", a="A", b="C", role="secondary"),
        Hyp(metric="cer", estimand="micro", a="B", b="C", role="secondary"),
    ]
    resultat = monter(tmp_path, DOCS_8, TROIS).executer(
        vue_texte("cer"), hypotheses=[*principales, *secondaires]
    )

    def p_attendue(h: Hyp) -> float:
        if h.estimand == "micro":
            return p_sf(_e(DOCS_8, h.a, h.b))
        ecarts = _e(DOCS_8, h.a, h.b)
        return p_sf([e / d.n for e, d in zip(ecarts, DOCS_8, strict=True)])

    par_famille = [
        holm([p_attendue(h) for h in groupe]) for groupe in (principales, secondaires)
    ]
    une_famille = holm([p_attendue(h) for h in (*principales, *secondaires)])
    attendues = [*par_famille[0], *par_famille[1]]
    assert attendues != pytest.approx(une_famille), "précondition : deux ≠ une"
    lignes = [
        enregistrement(resultat, "v", "cer", h.estimand, h.a, h.b)
        for h in (*principales, *secondaires)
    ]
    assert [x.p_holm() for x in lignes] == pytest.approx(attendues, abs=1e-12)
    assert [x.famille() for x in lignes] == ["primary"] * 2 + ["secondary"] * 3
    assert famille_publiee(resultat, "primary") == (2, n0_requis(2))
    assert famille_publiee(resultat, "secondary") == (3, n0_requis(3))
