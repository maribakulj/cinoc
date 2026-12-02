"""Tranche I · A8 : SF par grappe (``CONTRATS.md`` § 2.1 c « Grappes », § 2.1 d,
§ 3 A8, B3, § 4.2 ``test_bootstrap__grappes_documentaires_declarables``).

Les grappes sont déclarées par le corpus (``DocumentRef.cluster``). SF échange
A et B **au niveau de la grappe** ; n est le nombre de grappes ; les grappes sont
triées par leur plus petit id de document, donc en singletons SF par grappe =
SF par document, **bit à bit** (``k1_grappes_singletons_ordre.py`` : trié par
id de grappe, « c10 » < « c2 » change les tirages). Avec au plus 5 grappes
(BNL), aucun Δ n'est rejetable : p ≥ 1/16 et l'IC n'est pas borné.

Oracle : énumération des 2^n échanges sur les sommes par grappe (``p_sf``,
``ic_sf``). Une répétition n'est jamais une unité d'inférence (A8 ; § 2.1 d,
Complément : des répétitions sont des ``RunResult`` distincts, aucune inférence
ne les combine en 1.0) : rien à tester.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests.adversarial.inference._inference import (
    ALPHA,
    MM,
    PROFIL_RUN,
    SEUIL_ENUMERATION,
    Doc,
    Hyp,
    aucun_rejet,
    doc_texte,
    enregistrement,
    famille_publiee,
    ic_sf,
    monter,
    p_sf,
    vue_texte,
)

pytestmark = pytest.mark.tranche("I")

PAIRE = ("A", "B")


def _en_grappes(docs: Sequence[Doc], grappes: Sequence[str | None]) -> list[Doc]:
    return [
        Doc(id=d.id, n=d.n, err=d.err, cluster=g)
        for d, g in zip(docs, grappes, strict=True)
    ]


# --------------------------------------------------------------------------
# Deux groupements donnent deux résultats ; les singletons égalent le document
# --------------------------------------------------------------------------

#: e_d = e_A − e_B = (4, 8, −3, 2, 7, 6), 100 caractères chacun. Les p exactes
#: valent 0,09375 (par document), 0,5 (g1 : (0 1)(2 3)(4 5)), 0,25 (g2 :
#: (0 3)(1 4)(2 5)) : trois résultats distincts.
E_SIX = (4, 8, -3, 2, 7, 6)
SIX = [doc_texte(i, 100, A=5 + e, B=5) for i, e in enumerate(E_SIX)]
G1 = ("g1", "g1", "g2", "g2", "g3", "g3")
G2 = ("h1", "h2", "h3", "h1", "h2", "h3")


def _attendu_par_grappe(grappes: Sequence[str]) -> tuple[float, tuple[float, float]]:
    """(p, IC) de SF sur les sommes par grappe (oracle)."""
    noms = sorted(set(grappes), key=lambda g: grappes.index(g))
    e = [
        float(sum(x for x, g in zip(E_SIX, grappes, strict=True) if g == c))
        for c in noms
    ]
    n = [float(100 * sum(1 for g in grappes if g == c)) for c in noms]
    return p_sf(e), ic_sf(e, n)


def test_sf_micro__deux_groupements_deux_resultats(tmp_path: Path) -> None:
    """A8, § 4.2 (C09) : deux groupements des mêmes six documents donnent deux
    résultats SF distincts, chacun égal à l'énumération des échanges **par
    grappe** (la grappe est l'unité : n = 3, pas 6) ; en singletons, le résultat
    est celui de SF par document (n = 6)."""
    singletons = tuple(f"s{i}" for i in range(6))
    publies = {}
    for nom, grappes in (("g1", G1), ("g2", G2), ("singletons", singletons)):
        racine = tmp_path / nom
        resultat = monter(racine, _en_grappes(SIX, grappes), PAIRE).executer(
            vue_texte("cer"), tout_declarer=MM
        )
        publies[nom] = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    attendus = {
        "g1": _attendu_par_grappe(G1),
        "g2": _attendu_par_grappe(G2),
        "singletons": _attendu_par_grappe(singletons),
    }
    assert len({round(p, 6) for p, _ in attendus.values()}) == 3, "précondition"
    for nom, (p, ic) in attendus.items():
        assert publies[nom].p() == pytest.approx(p, abs=1e-12), nom
        assert publies[nom].ic() == pytest.approx(ic, abs=1e-9), nom
    assert publies["g1"].n_units() == 3 and publies["singletons"].n_units() == 6
    assert (publies["g1"].unite(), publies["singletons"].unite()) == ("cluster",) * 2


def test_sf_micro__l_unite_sans_grappe_est_le_document(tmp_path: Path) -> None:
    """A8 : sans grappe déclarée, l'unité de rééchantillonnage est le document
    (n = 6) ; le résultat égale celui de singletons déclarés."""
    sans = enregistrement(
        monter(tmp_path / "sans", SIX, PAIRE).executer(
            vue_texte("cer"), tout_declarer=MM
        ),
        "v",
        "cer",
        "micro",
        *PAIRE,
    )
    singletons = tuple(f"s{i}" for i in range(6))
    avec = enregistrement(
        monter(tmp_path / "avec", _en_grappes(SIX, singletons), PAIRE).executer(
            vue_texte("cer"), tout_declarer=MM
        ),
        "v",
        "cer",
        "micro",
        *PAIRE,
    )
    assert (sans.n_units(), sans.unite()) == (6, "document")
    assert (sans.p(), sans.ic()) == (avec.p(), avec.ic())


# --------------------------------------------------------------------------
# Singletons = SF par document, bit à bit, même en tirages
# --------------------------------------------------------------------------


def _docs(n: int, graine: int = 5) -> list[Doc]:
    """``n`` documents d01…d{n} de longueurs et d'erreurs tirées (graine fixée)."""
    rng = np.random.default_rng(graine)
    return [
        doc_texte(i, int(longueur), A=int(a), B=int(b))
        for i, (longueur, a, b) in enumerate(
            zip(
                rng.integers(40, 160, n),
                rng.integers(2, 14, n),
                rng.integers(0, 10, n),
                strict=True,
            ),
            start=1,
        )
    ]


def _vingt() -> list[Doc]:
    """Vingt documents (2^20 > 2^16 : SF tire ses échanges) d'ids d01…d20."""
    return _docs(20)


@pytest.mark.parametrize("estimande", ["micro", "macro"])
def test_sf__singletons_egalent_sf_par_document_bit_a_bit(
    tmp_path: Path, estimande: str
) -> None:
    """A8, ``k1_grappes_singletons_ordre`` : vingt documents (SF tire ses
    échanges), avec ou sans grappes **singletons** nommées c1…c20 — qui ne se
    trient pas comme d01…d20 (« c10 » < « c2 »). Les grappes sont triées par leur
    plus petit id de document : p et IC sont identiques **au bit près**."""
    docs = _vingt()
    assert len(docs) > SEUIL_ENUMERATION
    grappes = [f"c{int(d.id[1:])}" for d in docs]
    assert sorted(range(20), key=lambda i: grappes[i]) != list(range(20)), "précond."
    sans = enregistrement(
        monter(tmp_path / "sans", docs, PAIRE).executer(
            vue_texte("cer"), tout_declarer=MM
        ),
        "v",
        "cer",
        estimande,
        *PAIRE,
    )
    avec = enregistrement(
        monter(tmp_path / "avec", _en_grappes(docs, grappes), PAIRE).executer(
            vue_texte("cer"), tout_declarer=MM
        ),
        "v",
        "cer",
        estimande,
        *PAIRE,
    )
    assert sans.p() is not None
    assert (sans.p(), sans.ic()) == (avec.p(), avec.ic())  # == : pas d'approx


@settings(PROFIL_RUN, max_examples=6)
@given(st.permutations(range(18)))
def test_sf__le_nom_des_grappes_ne_change_pas_le_resultat(
    tmp_path_factory: pytest.TempPathFactory, noms: list[int]
) -> None:
    """A8 (P) : dix-huit grappes de deux documents (SF tire ses échanges) :
    renommer les grappes — même partition, autres étiquettes — ne change ni p ni
    IC, puisque l'ordre est celui du plus petit id de document, pas celui du nom."""
    base = _docs(36, graine=9)
    reference = [f"a{i // 2:02d}" for i in range(36)]
    permute = [f"a{noms[i // 2]:02d}" for i in range(36)]
    racine = tmp_path_factory.mktemp("noms")
    p = [
        enregistrement(
            monter(racine / str(k), _en_grappes(base, grappes), PAIRE).executer(
                vue_texte("cer"), tout_declarer=MM
            ),
            "v",
            "cer",
            "micro",
            *PAIRE,
        )
        for k, grappes in enumerate((reference, permute))
    ]
    assert p[0].n_units() == 18
    assert (p[0].p(), p[0].ic()) == (p[1].p(), p[1].ic())


# --------------------------------------------------------------------------
# Cinq grappes (BNL) : aucun rejet possible, IC non borné
# --------------------------------------------------------------------------


def _cinq_grappes() -> list[Doc]:
    """Quinze documents en cinq grappes de trois ; A pire dans **chaque** document."""
    return [
        Doc(id=f"d{i:02d}", n=100, err={"A": 10 + i, "B": 2}, cluster=f"c{i // 3}")
        for i in range(15)
    ]


def test_sf_micro__cinq_grappes_p_minimale_1_sur_16_et_ic_non_borne(
    tmp_path: Path,
) -> None:
    """A3, § 2.1 d (C3) : avec au plus 5 unités, SF a p ≥ 2^(1 − 5) = 1/16 :
    aucun Δ n'est rejetable, quelle que soit sa taille (ici, A est pire dans les
    quinze documents), et l'IC {δ : p(δ) > α} n'est pas borné (p(±∞) = 1/16 > α)."""
    docs = _cinq_grappes()
    resultat = monter(tmp_path, docs, PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM
    )
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    assert (rec.n_units(), rec.n_nonzero(), rec.unite()) == (5, 5, "cluster")
    assert rec.p() == pytest.approx(0.0625, abs=1e-12) and rec.p() > ALPHA  # type: ignore[operator]
    assert rec.ic_non_borne(), f"IC publié {rec.ic()} : attendu non borné"


def test_sf_micro__famille_declaree_sans_rejet_possible_avec_5_unites(
    tmp_path: Path,
) -> None:
    """A3 : « aucun rejet possible dans la famille » si max n₀ < 1 + log₂(m/α) :
    cinq grappes (``n_nonzero`` = 5), une hypothèse déclarée (m = 1 :
    ``n0_required`` = 6) → la famille le publie (5 < 6), la ligne a p ≥ 1/16
    et n'est pas rejetée."""
    hyp = Hyp(metric="cer", estimand="micro", a="A", b="B")
    resultat = monter(tmp_path, _cinq_grappes(), PAIRE).executer(
        vue_texte("cer"), hypotheses=[hyp]
    )
    rec = enregistrement(resultat, "v", "cer", "micro", *PAIRE)
    m, n0 = famille_publiee(resultat, "primary")
    assert (m, n0) == (1, 6)
    assert rec.n_nonzero() == 5 and aucun_rejet(5, m)
    assert not rec.rejetee() and rec.p_holm() >= 0.0625  # type: ignore[operator]


def test_sf_macro__unite_grappe_moyenne_ponderee_des_differences(
    tmp_path: Path,
) -> None:
    """§ 2.1 d, Précisions (« Grappes ») : pour le macro, l'unité de SF est la
    grappe, avec d_g = moyenne pondérée (B3) des r_A,d − r_B,d de ses documents
    dans D^M_AB. Pondération ``cluster`` (moyenne des moyennes par grappe) : d_g est
    la moyenne simple de ses documents. Six documents de longueurs différentes en
    trois grappes : p = énumération sur (d_g), Δ = moyenne des d_g."""
    longueurs = (50, 100, 80, 120, 60, 90)
    erreurs_a = (6, 9, 12, 7, 11, 3)
    erreurs_b = (2, 4, 3, 8, 1, 1)
    docs = [
        doc_texte(i, n, A=a, B=b)
        for i, (n, a, b) in enumerate(zip(longueurs, erreurs_a, erreurs_b, strict=True))
    ]
    grappes = G1
    resultat = monter(tmp_path, _en_grappes(docs, grappes), PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM
    )
    r = [a / n - b / n for n, a, b in zip(longueurs, erreurs_a, erreurs_b, strict=True)]
    d_g = [(r[0] + r[1]) / 2, (r[2] + r[3]) / 2, (r[4] + r[5]) / 2]
    rec = enregistrement(resultat, "v", "cer", "macro", *PAIRE)
    assert (rec.unite(), rec.n_units()) == ("cluster", 3)
    assert rec.p() == pytest.approx(p_sf(d_g), abs=1e-12)
    assert rec.delta() == pytest.approx(sum(d_g) / 3, abs=1e-12)


def test_sf_macro__ponderation_document_d_g_est_la_somme(tmp_path: Path) -> None:
    """§ 2.1 d, Complément : sous la pondération ``document``, d_g est la **somme**
    des r_A,d − r_B,d des documents de la grappe (la statistique de SF reste
    Σ_g ε_g·d_g), non leur moyenne. Dix documents en six grappes de tailles
    inégales : p = énumération des 2⁶ échanges sur les sommes (1,0), qui diffère de
    celle des moyennes (0,8125, précondition) ; la grappe est l'unité."""
    longueurs = (52, 85, 137, 53, 78, 80, 130, 60, 90, 66)
    erreurs_a = (0, 11, 0, 4, 7, 7, 1, 14, 11, 14)
    erreurs_b = (1, 10, 4, 8, 13, 4, 10, 2, 4, 14)
    grappes = ("g0", "g0", "g0", "g1", "g2", "g2", "g3", "g4", "g4", "g5")
    docs = [
        doc_texte(i, n, A=a, B=b)
        for i, (n, a, b) in enumerate(zip(longueurs, erreurs_a, erreurs_b, strict=True))
    ]
    r = [a / n - b / n for n, a, b in zip(longueurs, erreurs_a, erreurs_b, strict=True)]
    noms = sorted(set(grappes))
    sommes = [sum(x for x, g in zip(r, grappes, strict=True) if g == c) for c in noms]
    moyennes = [s / grappes.count(c) for s, c in zip(sommes, noms, strict=True)]
    assert p_sf(sommes) != pytest.approx(p_sf(moyennes), abs=0.05), "précondition"
    resultat = monter(tmp_path, _en_grappes(docs, grappes), PAIRE).executer(
        vue_texte("cer"), tout_declarer=MM, ponderation="document"
    )
    rec = enregistrement(resultat, "v", "cer", "macro", *PAIRE)
    assert (rec.unite(), rec.n_units()) == ("cluster", 6)
    assert rec.p() == pytest.approx(p_sf(sommes), abs=1e-12)
