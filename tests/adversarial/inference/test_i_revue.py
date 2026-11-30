"""Tranche I · contre-expertise de `5284a00` (``CONTRATS.md`` § 2.1 d, « Après la
contre-expertise de `5284a00` » et puce « IC borné »).

Scripts de la revue portés (``scratchpad/revue-i/s/``) :

- B1 ``s1_sf_vs_oracle``, ``s1b_macro_ci_minimal``, ``s1c_incoherence_p_ic``,
  ``s15_tolerance`` : SF en **arithmétique exacte** (macro comme micro) ;
- M1 ``s3_grappes_ordre`` : les rangs sous grappes déclarées portent sur les
  agrégats par grappe ;
- M2 ``s12_rangs_ordre`` : A10 pour les rangs tirés ;
- M3 ``s7_n0_informatives`` : ``n_nonzero`` remplace ``n_informative`` ; un IC est
  borné **si et seulement si** l'inversion le borne ;
- M4 ``s8_bnl``, ``s9_dresden`` : grappes BNL déclarées dans les specs, antériorité
  de la famille dite par le README ;
- mineurs : matrice tirée jamais en cache ; README Dresden.

Oracle : ``_exact`` (``Fraction`` et entiers, aucune tolérance flottante). Lecture :
``_inference`` (lignes sous ``rows``).
"""

from __future__ import annotations

import gc
import random
import re
import tracemalloc
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st
from scipy import stats

from cinoc.reports.renderer import default_report_renderer
from tests.adversarial.inference._exact import ci_exact, p_exact
from tests.adversarial.inference._inference import (
    ALPHA,
    MM,
    PROFIL_RUN,
    Doc,
    Hyp,
    analyse_de_rangs,
    aucun_rejet,
    doc_texte,
    enregistrement,
    friedman_exact,
    ic_sf,
    monter,
    p_sf,
    vue_texte,
    wilcoxon_exact,
)

pytestmark = pytest.mark.tranche("I")

PAIRE = ("A", "B")
RACINE = Path(__file__).resolve().parents[3]
CAMPAGNE = RACINE / "campaigns" / "2026-11-26-reference"


def _un_ulp(x: float | None, attendu: Fraction | None) -> bool:
    """``x`` est la conversion en flottant de ``attendu`` (à un ulp près : la
    seule opération flottante permise est cette conversion)."""
    if attendu is None or x is None:
        return attendu is None and x is None
    return abs(x - float(attendu)) <= 2 * np.spacing(abs(float(attendu)))


# --------------------------------------------------------------------------
# L'oracle exact lui-même (vert : il n'appelle pas Cinoc)
# --------------------------------------------------------------------------


@pytest.mark.parametrize("graine", range(4))
def test_oracle_exact__egale_l_oracle_flottant_sur_des_entiers(graine: int) -> None:
    """``_exact`` (Fraction) et ``_inference.ic_sf`` (flottants) disent la même
    chose sur des entiers ; seul le premier est exact sur des rationnels."""
    rng = random.Random(graine)
    u = rng.randint(3, 6)
    e = [rng.randint(-6, 6) for _ in range(u)]
    n = [rng.choice([0, 1, 3, 5, 8]) for _ in range(u)]
    n[0] = n[0] or 4
    fe, fn = [Fraction(x) for x in e], [Fraction(x) for x in n]
    assert float(p_exact(fe, fn)) == pytest.approx(p_sf([float(x) for x in e]))
    bas, haut, morceaux = ci_exact(fe, fn)
    attendu = ic_sf([float(x) for x in e], [float(x) for x in n])
    assert morceaux == 1
    assert (-np.inf if bas is None else float(bas)) == pytest.approx(attendu[0])
    assert (np.inf if haut is None else float(haut)) == pytest.approx(attendu[1])


# --------------------------------------------------------------------------
# B1 : SF macro (et micro) en arithmétique exacte
# --------------------------------------------------------------------------

LONGUEURS_RATIONNELLES = (3, 7, 10, 11, 13)


def _docs_rationnels(graine: int, u: int) -> list[Doc]:
    """``u`` documents de longueurs 3, 7, 10, 11 ou 13 : leurs CER sont des k/n."""
    rng = random.Random(graine)
    docs = []
    for i in range(u):
        n = rng.choice(LONGUEURS_RATIONNELLES)
        docs.append(
            doc_texte(i, n, A=rng.randint(0, n), B=rng.randint(0, n)),
        )
    return docs


def _unites_macro(docs: list[Doc]) -> tuple[list[Fraction], list[Fraction]]:
    """(d_d, 1) : d_d = r_A,d − r_B,d, **exact**, sur D^M (références non vides)."""
    d = [
        Fraction(x.err["A"], x.n) - Fraction(x.err["B"], x.n)  # type: ignore[arg-type]
        for x in docs
        if x.n > 0
    ]
    return d, [Fraction(1)] * len(d)


def _unites_micro(docs: list[Doc]) -> tuple[list[Fraction], list[Fraction]]:
    return (
        [Fraction(x.err["A"] - x.err["B"]) for x in docs],  # type: ignore[operator]
        [Fraction(x.n) for x in docs],
    )


@pytest.mark.parametrize("graine", range(14))
@pytest.mark.parametrize("estimande", MM)
def test_sf__p_et_ic_egaux_a_l_oracle_exact_sur_des_scalaires_rationnels(
    tmp_path: Path, graine: int, estimande: str
) -> None:
    """B1, ``s1_sf_vs_oracle`` : sur des scalaires rationnels (k/n), la p publiée
    est **égale** à k/2^n de l'énumération exacte (sans tolérance) et les bornes de
    l'IC sont les racines exactes de l'inversion, converties en flottant (une seule
    opération flottante). Mêmes jeux pour le micro (entiers) et le macro."""
    docs = _docs_rationnels(graine, 4 + graine % 4)
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM, analyses=None
    )
    unites = _unites_macro(docs) if estimande == "macro" else _unites_micro(docs)
    if sum(unites[1]) == 0:
        pytest.skip("référence entièrement vide")  # pragma: no cover
    rec = enregistrement(resultat, "v", "cer", estimande, *PAIRE)
    assert rec.p() == float(p_exact(*unites)), (rec.p(), p_exact(*unites))
    bas, haut, morceaux = ci_exact(*unites)
    assert morceaux == 1
    ic = rec.ic()
    assert ic is not None
    publie = (None if ic[0] == -np.inf else ic[0], None if ic[1] == np.inf else ic[1])
    assert _un_ulp(publie[0], bas) and _un_ulp(publie[1], haut), (publie, (bas, haut))


def test_macro__ic_non_borne_a_quatre_unites(tmp_path: Path) -> None:
    """B1, ``s1b_macro_ci_minimal`` : quatre unités, d = (−2/15, 9/11, −5/11, 5/22),
    n_u = 1. 2^4 = 16 vecteurs : l'identité (et son opposé) compte pour tout δ, donc
    p(δ) ≥ 2/16 > α partout : l'inversion exacte est ]−∞, +∞[ et l'IC publié n'a
    aucune borne (``ci_low`` et ``ci_high`` absents)."""
    docs = [
        doc_texte(0, 15, A=0, B=2),  # −2/15
        doc_texte(1, 11, A=9, B=0),  # +9/11
        doc_texte(2, 11, A=0, B=5),  # −5/11
        doc_texte(3, 22, A=5, B=0),  # +5/22
    ]
    unites = _unites_macro(docs)
    assert ci_exact(*unites)[:2] == (None, None)
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM, analyses=None
    )
    rec = enregistrement(resultat, "v", "cer", "macro", *PAIRE)
    assert rec.ic() == (-np.inf, np.inf), rec.noeud


def test_macro__la_tolerance_flottante_ne_confond_pas_deux_sommes_distinctes(
    tmp_path: Path,
) -> None:
    """B1, ``s15_tolerance`` : une tolérance de 1e-9·Σ|d| compte comme ex æquo des
    sommes **distinctes**. Deux documents quasi opposés, d₁ = 1/50 000 et
    d₂ = −1/50 001 (S = d₁ + d₂ = 4·10⁻¹⁰ > 0), et trois pages à 1/2 : le
    sous-ensemble {1, 2} a une somme strictement positive, donc ne compte pas ;
    l'énumération exacte et le code à tolérance rendent des p **différentes**."""
    docs = [
        doc_texte(0, 50_000, A=1, B=0),
        doc_texte(1, 50_001, A=0, B=1),
        doc_texte(2, 10, A=5, B=0),
        doc_texte(3, 10, A=5, B=0),
        doc_texte(4, 10, A=5, B=0),
    ]
    unites = _unites_macro(docs)
    exacte = p_exact(*unites)
    assert abs(float(exacte) - p_sf([float(x) for x in unites[0]])) > 0.05, "précond."
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM, analyses=None
    )
    rec = enregistrement(resultat, "v", "cer", "macro", *PAIRE)
    assert rec.p() == float(exacte), (rec.p(), exacte)


@settings(PROFIL_RUN, max_examples=15)
@given(
    st.lists(
        st.tuples(
            st.sampled_from(LONGUEURS_RATIONNELLES),
            st.integers(0, 13),
            st.integers(0, 13),
        ),
        min_size=4,
        max_size=6,
    )
)
def test_sf_macro__p_ic_oracle_et_coherence_pour_tout_jeu_rationnel(
    tmp_path_factory: pytest.TempPathFactory, jeu: list[tuple[int, int, int]]
) -> None:
    """B1 (P), ``s1c_incoherence_p_ic`` : pour tout jeu de 4 à 6 scalaires k/n, la p
    et l'IC publiés égalent l'oracle exact et **se contredisent jamais** : p ≤ α ⇔
    0 ∉ IC (l'incohérence de la revue, p > α avec 0 hors de l'IC, vient de
    la tolérance flottante)."""
    docs = [
        doc_texte(i, n, A=min(a, n), B=min(b, n)) for i, (n, a, b) in enumerate(jeu)
    ]
    racine = tmp_path_factory.mktemp("macro")
    resultat = monter(racine, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM, analyses=None
    )
    unites = _unites_macro(docs)
    rec = enregistrement(resultat, "v", "cer", "macro", *PAIRE)
    assert rec.p() == float(p_exact(*unites))
    bas, haut, _ = ci_exact(*unites)
    ic = rec.ic()
    assert ic is not None
    zero_dans_ic = (bas is None or bas <= 0) and (haut is None or haut >= 0)
    assert (rec.p() <= ALPHA) == (not zero_dans_ic)  # type: ignore[operator]
    assert _un_ulp(None if ic[0] == -np.inf else ic[0], bas)
    assert _un_ulp(None if ic[1] == np.inf else ic[1], haut)


# --------------------------------------------------------------------------
# M1 : les rangs sous grappes déclarées portent sur les agrégats par grappe
# --------------------------------------------------------------------------

LONGUEUR_RANGS = 64  # 2^6 : les CER e/64 sont exacts en binaire


def _douze_en_six_grappes() -> list[Doc]:
    """Douze documents de 64 caractères en six grappes de deux ; trois pipelines."""
    rng = random.Random(4)
    return [
        Doc(
            id=f"d{i:02d}",
            n=LONGUEUR_RANGS,
            err={
                "A": rng.randint(2, 12),
                "B": rng.randint(2, 12),
                "C": rng.randint(2, 12),
            },
            cluster=f"g{i // 2}",
        )
        for i in range(12)
    ]


def _taux_par_grappe(docs: list[Doc], pipeline: str) -> list[Fraction]:
    """Le macro de chaque grappe sous la pondération ``cluster`` : la moyenne exacte
    des CER de ses documents, dans l'ordre du plus petit id."""
    groupes: dict[str, list[Doc]] = {}
    for d in docs:
        groupes.setdefault(d.cluster or d.id, []).append(d)
    ordre = sorted(groupes, key=lambda g: min(x.id for x in groupes[g]))
    return [
        sum(
            (Fraction(x.err[pipeline], x.n) for x in groupes[g]),  # type: ignore[arg-type]
            Fraction(0),
        )
        / len(groupes[g])
        for g in ordre
    ]


def test_rangs__wilcoxon_sous_grappes_porte_sur_les_agregats_par_grappe(
    tmp_path: Path,
) -> None:
    """M1, ``s3_grappes_ordre`` : sous grappes déclarées, le Wilcoxon porte sur les
    macros par grappe (6 unités, non les 12 documents) : ``n_documents`` = 6 et la
    p est l'énumération exacte des différences de moyennes par grappe."""
    docs = _douze_en_six_grappes()
    resultat = monter(tmp_path, docs, ("A", "B", "C")).executer(
        vue_texte("cer"), tout_declarer=MM, analyses=None
    )
    a, b = (_taux_par_grappe(docs, p) for p in ("A", "B"))
    attendu = wilcoxon_exact([x - y for x, y in zip(a, b, strict=True)])
    rangs = analyse_de_rangs(resultat, "v", "cer", ("A", "B"))
    assert rangs.n_documents() == 6, rangs.noeud
    assert rangs.p() == pytest.approx(attendu, abs=1e-12)


def test_rangs__friedman_sous_grappes_porte_sur_les_agregats_par_grappe(
    tmp_path: Path,
) -> None:
    """M1 : même chose pour Friedman (3 pipelines, 6 grappes : (3!)^6 = 46 656 ≤ 2^16,
    énuméré) : effectif = nombre de grappes, p = permutation des rangs des macros par
    grappe."""
    docs = _douze_en_six_grappes()
    resultat = monter(tmp_path, docs, ("A", "B", "C")).executer(
        vue_texte("cer"), tout_declarer=MM, analyses=None
    )
    colonnes = [_taux_par_grappe(docs, p) for p in ("A", "B", "C")]
    lignes = [[colonnes[j][g] for j in range(3)] for g in range(6)]
    rangs = analyse_de_rangs(resultat, "v", "cer", ("A", "B", "C"))
    assert rangs.n_documents() == 6, rangs.noeud
    assert rangs.p() == pytest.approx(friedman_exact(lignes), abs=1e-12)


# --------------------------------------------------------------------------
# M2 : A10 pour les rangs tirés
# --------------------------------------------------------------------------


def _vingt_quatre() -> list[Doc]:
    rng = random.Random(21)
    return [
        Doc(
            id=f"d{i:02d}",
            n=LONGUEUR_RANGS,
            err={
                "A": rng.randint(2, 14),
                "B": rng.randint(1, 12),
                "C": rng.randint(2, 13),
            },
        )
        for i in range(24)
    ]


def _lignes_de_rangs(resultat: object) -> list[tuple[object, ...]]:
    return [
        (
            r.test,
            r.pipelines,
            r.n_documents,
            r.n_nonzero,
            r.n_draws,
            r.seed,
            r.p,
            tuple(x.p for x in r.pairwise),
        )
        for a in resultat.analyses  # type: ignore[attr-defined]
        if a.payload.kind == "rank_analyses"
        for r in a.payload.rows
    ]


@settings(PROFIL_RUN, max_examples=4)
@given(st.permutations(range(24)))
def test_rangs_tires__invariants_par_l_ordre_des_documents_bit_a_bit(
    tmp_path_factory: pytest.TempPathFactory, ordre: list[int]
) -> None:
    """M2 (P), ``s12_rangs_ordre`` : 24 documents (Wilcoxon à plus de 16 différences
    non nulles et Friedman (3!)^24 > 2^16 : permutations **tirées**). Permuter l'ordre
    des documents de la spec (mêmes ids, mêmes sorties) ne change ni la p du Wilcoxon,
    ni celle du Friedman, ni les p de Nemenyi : les unités sont triées par id avant
    tout calcul (A10)."""
    docs = _vingt_quatre()
    racine = tmp_path_factory.mktemp("rangs")
    avant = monter(racine / "a", docs, ("A", "B", "C")).executer(
        vue_texte("cer"), analyses=None
    )
    apres = monter(racine / "b", docs, ("A", "B", "C"), ordre_spec=ordre).executer(
        vue_texte("cer"), analyses=None
    )
    lignes = _lignes_de_rangs(avant)
    assert any(ligne[4] is not None for ligne in lignes), "précondition : tirages"
    assert lignes == _lignes_de_rangs(apres)


def test_rangs_tires__wilcoxon_egale_scipy_sur_les_unites_triees_par_id(
    tmp_path: Path,
) -> None:
    """M2 : la p tirée du Wilcoxon est l'appel de scipy sur les différences **dans
    l'ordre des ids** (``PermutationMethod(n_resamples=B, rng=Generator(PCG64(seed)))``,
    B et seed publiés), zéros retirés, même quand la spec range les documents
    autrement."""
    docs = _vingt_quatre()
    ordre = list(reversed(range(24)))
    resultat = monter(tmp_path, docs, ("A", "B")).executer(
        vue_texte("cer"), analyses=None
    )
    renverse = monter(tmp_path / "r", docs, ("A", "B"), ordre_spec=ordre).executer(
        vue_texte("cer"), analyses=None
    )
    rangs = analyse_de_rangs(renverse, "v", "cer", ("A", "B"))
    assert rangs.n_draws() is not None
    triees = sorted(docs, key=lambda d: d.id)
    d = np.array([(x.err["A"] - x.err["B"]) / LONGUEUR_RANGS for x in triees])  # type: ignore[operator]
    # § 2.1 d (après la seconde passe) : les différences nulles sont retirées avant la
    # permutation, énumérée ou tirée — une seule règle, qui fixe aussi le flux tiré.
    d = d[d != 0]
    attendu = stats.wilcoxon(
        d,
        zero_method="wilcox",
        method=stats.PermutationMethod(
            n_resamples=rangs.n_draws(),
            rng=np.random.Generator(np.random.PCG64(rangs.graine())),
        ),
    ).pvalue
    assert rangs.p() == float(attendu)
    assert analyse_de_rangs(resultat, "v", "cer", ("A", "B")).p() == float(attendu)


# --------------------------------------------------------------------------
# M3 : n_nonzero remplace n_informative ; IC borné ssi l'inversion le borne
# --------------------------------------------------------------------------


def _s7() -> list[Doc]:
    """Cinq pages de 40 caractères où A est pire de 5 + i erreurs, plus une page à
    **référence vide** où A invente 4 caractères de plus que B (n_d = 0, e_d ≠ 0)."""
    return [doc_texte(i, 40, A=6 + i, B=1) for i in range(5)] + [
        Doc(id="d05", n=0, err={"A": 4, "B": 0})
    ]


def test_n0__n_nonzero_publie_et_n_informative_retire(tmp_path: Path) -> None:
    """M3, ``s7_n0_informatives`` : la ligne publie ``n_nonzero`` = #{unités à
    r_d(0) ≠ 0} (6 ici : la page vide compte, e_d = 4) et **plus** ``n_informative``
    (retiré). Une septième page identique des deux côtés (e_d = 0) ne change pas
    ``n_nonzero`` mais ajoute une unité."""
    docs = [*_s7(), doc_texte(6, 40, A=3, B=3)]
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), hypotheses=[Hyp("cer", "micro", "A", "B")], analyses=None
    )
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    assert (rec.n_units(), rec.n_nonzero()) == (7, 6)
    assert "n_informative" not in rec.noeud, "n_informative est retiré (§ 2.1 d)"


def _phrase_famille(resultat: object) -> str:
    html = default_report_renderer().render(resultat, lang="fr")  # type: ignore[arg-type]
    trouve = re.search(r"Famille principale[^<]*", html)
    assert trouve, "le rapport ne porte pas la phrase de la famille principale"
    return trouve.group(0)


def test_n0__un_rejet_possible_quand_la_page_a_reference_vide_est_non_nulle(
    tmp_path: Path,
) -> None:
    """M3, ``s7`` : cinq pages informatives + une page à référence vide non nulle :
    n_nonzero = 6, p minimale 2^(1−6) = 0,031 < α/m = 0,05 : un rejet est possible
    (p = 2/64, p_holm < α), et le rapport le dit — il disait « aucun rejet possible »
    pour 5 unités informatives < 6."""
    resultat = monter(tmp_path, _s7(), PAIRE).executer(
        vue_texte("cer"), hypotheses=[Hyp("cer", "micro", "A", "B")], analyses=None
    )
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    assert rec.p() == pytest.approx(2 / 64) and rec.rejetee()
    assert not aucun_rejet(6, 1)
    phrase = _phrase_famille(resultat)
    assert "un rejet y est possible" in phrase, phrase
    assert "aucun rejet possible" not in phrase


def test_n0__aucun_rejet_possible_quand_peu_d_unites_sont_non_nulles(
    tmp_path: Path,
) -> None:
    """M3 : huit pages dont **trois** seulement diffèrent entre A et B (n_nonzero =
    3, 8 unités informatives) : 2^(1−3) = 0,25 > α/m : aucun rejet possible, bien que
    huit unités informatives dépassent n₀ = 6. Le rapport dit « aucun rejet
    possible » ; p ≥ 2^(1−n_nonzero)."""
    docs = [doc_texte(i, 40, A=4 + i, B=1) for i in range(3)] + [
        doc_texte(i, 40, A=2, B=2) for i in range(3, 8)
    ]
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), hypotheses=[Hyp("cer", "micro", "A", "B")], analyses=None
    )
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    assert (rec.n_units(), rec.n_nonzero()) == (8, 3)
    assert aucun_rejet(3, 1) and rec.p() >= 2.0 ** (1 - 3) - 1e-12  # type: ignore[operator]
    phrase = _phrase_famille(resultat)
    assert "aucun rejet possible" in phrase, phrase


def test_ic__borne_d_un_seul_cote_a_cinq_unites_informatives_et_une_page_vide(
    tmp_path: Path,
) -> None:
    """M3, ``s7`` : la condition « m_unités ≥ 6 » est fausse dès qu'une unité à
    n_d = 0 et e_d ≠ 0 entre dans la loi. L'inversion exacte de ce jeu est
    ]1/8 ; +∞[ : borne basse 0,125, aucune borne haute ; l'IC publié est celui-là, ni
    non borné des deux côtés (règle des 5 unités informatives), ni borné des deux."""
    unites = _unites_micro(_s7())
    bas, haut, morceaux = ci_exact(*unites)
    assert (bas, haut, morceaux) == (Fraction(1, 8), None, 1)
    resultat = monter(tmp_path, _s7(), PAIRE).executer(
        vue_texte("cer"), hypotheses=[Hyp("cer", "micro", "A", "B")], analyses=None
    )
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    assert rec.ic() == (0.125, np.inf)


# --------------------------------------------------------------------------
# M4 : les specs de campagne (grappes BNL, antériorité, README)
# --------------------------------------------------------------------------

#: Grappe = préfixe ``ALTO0000k`` du ``<fileName>`` de l'ALTO source de chaque page
#: (``scratchpad/s30/bnl/*.xml`` ; ``revue-i/s/s8_bnl.py``).
GRAPPES_BNL = {
    "0000": "ALTO00003", "0001": "ALTO00001", "0002": "ALTO00002",
    "0003": "ALTO00002", "0004": "ALTO00004", "0006": "ALTO00004",
    "0007": "ALTO00003", "0008": "ALTO00002", "0009": "ALTO00001",
    "0010": "ALTO00003", "0011": "ALTO00004", "0012": "ALTO00003",
    "0013": "ALTO00003", "0014": "ALTO00002", "0015": "ALTO00001",
    "0016": "ALTO00004", "0017": "ALTO00002", "0018": "ALTO00001",
    "0019": "ALTO00003", "0020": "ALTO00001", "0021": "ALTO00004",
    "0022": "ALTO00001", "0023": "ALTO00001", "0024": "ALTO00002",
    "0025": "ALTO00002", "0026": "ALTO00001", "0027": "ALTO00002",
    "0028": "ALTO00003", "0029": "ALTO00003", "0030": "ALTO00004",
    "0031": "ALTO00003", "0032": "ALTO00008", "0033": "ALTO00003",
    "0035": "ALTO00003", "0036": "ALTO00002", "0037": "ALTO00002",
    "0038": "ALTO00002",
}  # fmt: skip
SPECS_BNL = ("bnl", "bnl-local", "bnl-local-saknussemm", "bnl-sans-cle")
SPECS_DRESDEN = ("dresden", "dresden-local", "dresden-sans-cle")


def _corpus(nom: str) -> dict[str, object]:
    spec = yaml.safe_load((CAMPAGNE / f"{nom}.yaml").read_text(encoding="utf-8"))
    return spec["corpus"]  # type: ignore[no-any-return]


@pytest.mark.parametrize("nom", SPECS_BNL)
def test_spec_bnl__les_37_pages_declarent_leur_grappe_ponderation_document(
    nom: str,
) -> None:
    """M4 (§ 2.1 d, « Corpus BNL ») : chaque spec BNL déclare, pour chacune des 37
    pages, la grappe = la page ALTO source (préfixe ``ALTO0000k`` du ``<fileName>``) ;
    5 grappes (11, 11, 8, 6 et 1 pages) ; pondération ``document`` ; population
    cible : les pages. Sans cela, aucune inférence par grappe n'est publiable."""
    corpus = _corpus(nom)
    declarees = {d["id"]: d.get("cluster") for d in corpus["documents"]}  # type: ignore[attr-defined]
    # La spec S31L (protocole conservé, 58fd37f) ne porte qu'un sous-ensemble fixé
    # des pages (`complet[::8]`, `test_campaign_specs`) : chacune de ses pages porte
    # sa grappe, et les autres specs portent les 37.
    attendues = (
        {k: GRAPPES_BNL[k] for k in declarees if k in GRAPPES_BNL}
        if nom == "bnl-local-saknussemm"
        else GRAPPES_BNL
    )
    assert set(declarees) <= set(GRAPPES_BNL)
    assert declarees == attendues, {
        k: v for k, v in declarees.items() if attendues.get(k) != v
    }
    if nom != "bnl-local-saknussemm":
        assert len(set(declarees.values())) == 5
    assert corpus.get("cluster_weighting") == "document"
    assert "page" in str(corpus.get("target_population", "")).lower()


@pytest.mark.parametrize("nom", SPECS_DRESDEN)
def test_spec_dresden__aucune_grappe_declaree(nom: str) -> None:
    """M4 : Dresden ne déclare pas de grappe (le § 2.1 d le traite par pages) : aucun
    document n'a de ``cluster``, la pondération reste celle des documents."""
    corpus = _corpus(nom)
    assert not [d["id"] for d in corpus["documents"] if d.get("cluster")]  # type: ignore[attr-defined]
    assert corpus.get("cluster_weighting", "document") == "document"


def _section_inference() -> str:
    texte = (CAMPAGNE / "README.md").read_text(encoding="utf-8")
    debut = texte.index("## Hypothèses déclarées")
    fin = texte.index("\n## ", debut + 5)
    return texte[debut:fin]


def test_readme__dit_l_anteriorite_de_la_declaration_en_tete_de_la_section() -> None:
    """M4 (§ 2.1 d, « Antériorité de la déclaration ») : la famille des specs est
    déclarée **après** que les résultats de S30 sur les mêmes corpus ont été vus ; la
    relance v8 est une reproduction, pas une expérience indépendante. Le README le
    dit dans le premier paragraphe de la section des hypothèses, et ne présente
    aucune ligne comme une « confirmation indépendante » sans la nier."""
    section = _section_inference()
    paragraphes = [p for p in section.split("\n\n") if p.strip()]
    tete = " ".join(paragraphes[:2])  # titre + premier paragraphe
    assert re.search(r"(?is)apr[èe]s.{0,200}S30|S30.{0,200}apr[èe]s", tete), tete
    assert re.search(r"(?i)reproduction", tete), tete
    assert re.search(r"(?i)ind[ée]pendante", tete), tete
    for m in re.finditer(r"(?i)confirmation ind[ée]pendante", section):
        avant = section[max(0, m.start() - 60) : m.start()].lower()
        assert re.search(r"pas|aucune|ni |non", avant), section[
            m.start() - 60 : m.end()
        ]


def test_readme__dresden_e5_notee_sur_3_pages() -> None:
    """Mineur (§ 2.1 d, antériorité : « E5 Dresden sur 3 pages ») : la section dit
    que E5 n'est notée que sur **3** pages de Dresden (et non 4), donc qu'aucun
    rejet n'y est possible."""
    section = _section_inference()
    assert re.search(r"E5 notée sur 3", section), section
    assert not re.search(r"E5 notée sur 4", section)


# --------------------------------------------------------------------------
# Mineur : la matrice de signes tirée n'est jamais mise en cache
# --------------------------------------------------------------------------


def test_tirages__la_matrice_de_signes_tiree_n_est_jamais_en_cache(
    tmp_path: Path,
) -> None:
    """§ 2.1 d : « la matrice des signes n'est mise en cache que pour l'énumération
    (n ≤ 16) ; jamais une matrice tirée ». Vingt unités (SF et Wilcoxon tirent B =
    9 999 vecteurs, soit 1,6 Mo de signes) : après un premier run, deux runs de plus
    à **graines différentes** ne font pas croître la mémoire retenue de plus de 1 Mo
    (un cache à quatre entrées retiendrait 3,2 Mo). Mesure ``tracemalloc``, sans
    supposer le nom d'aucune fonction."""
    docs = [doc_texte(i, 40, A=3 + i % 5, B=1 + i % 3) for i in range(20)]

    def retenu(graine: int) -> int:
        monter(tmp_path / str(graine), docs, PAIRE).executer(
            vue_texte("cer"), tout_declarer=MM, graine=graine, analyses=None
        )
        gc.collect()
        return tracemalloc.get_traced_memory()[0]

    tracemalloc.start()
    try:
        retenu(0)
        avant = retenu(1)
        apres = retenu(2) and retenu(3)
    finally:
        tracemalloc.stop()
    assert apres - avant < 1_000_000, (
        f"{(apres - avant) / 1e6:.1f} Mo retenus par deux runs de plus : une "
        "matrice tirée est en cache"
    )
