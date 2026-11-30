"""Tranche 4 · M4, texte par région (§ 2.1 a « Texte par région (R2) », M4).

Le numérateur de ``region_cer`` compte, en une seule somme : les éditions sur les
paires bijectives, **le texte de l'hypothèse non apparié** (région inventée ou
déplacée) et **le texte de la référence non apparié** (région perdue). Le
dénominateur : les caractères de la référence. « Perdre une région n'est jamais
mieux noté qu'une coquille » (``k1_region_cer_reference_non_appariee.py``).

``line_identity_*`` sont ``not_applicable`` sans filiation (M4, § 2.4 a).
"""

from __future__ import annotations

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from cinoc.domain.layout import CanonicalLayout, LayoutPage
from tests.adversarial._hypothese import DETERMINISTE
from tests.adversarial.correspondance._correspondance import (
    detection,
    erreurs_region_cer,
    observer,
    region,
    une_page,
)

pytestmark = pytest.mark.tranche("4")

HAUT: tuple[int, int, int, int] = (0, 0, 100, 40)
BAS: tuple[int, int, int, int] = (0, 60, 100, 100)


def test_m4__perdre_une_region_n_est_jamais_mieux_note_qu_une_coquille() -> None:
    """``k1_region_cer_reference_non_appariee.py`` : la référence a deux régions
    de dix caractères. P ne trouve que la région du haut, parfaitement — mais la
    nomme « r_bas », l'id de l'**autre** région de la VT ; Q les trouve toutes
    deux et fait une faute de frappe. Sous le contrat, les ids n'interviennent
    pas : P = 10 / 20 (la région du bas, perdue, compte en suppressions), Q =
    1 / 20, donc P est strictement pire que Q."""
    ref = une_page([("r_haut", HAUT, "abcdefghij"), ("r_bas", BAS, "klmnopqrst")])
    p = une_page([("r_bas", HAUT, "abcdefghij")])
    q = une_page([("h1", HAUT, "abcdefghij"), ("h2", BAS, "klmnopqrsX")])
    assert erreurs_region_cer(ref, p) == (10, 20)
    assert erreurs_region_cer(ref, q) == (1, 20)


def test_m4__le_numerateur_somme_paires_hypothese_en_trop_et_reference_perdue() -> None:
    """Décomposition du numérateur (garde : vert avant et après) : la référence a
    « abc » (haut) et « de » (bas) ; l'hypothèse lit « abX » en haut (1 édition),
    ne trouve rien en bas (« de » perdu : 2) et invente « wxyz » au milieu (4 en
    insertions). Numérateur 1 + 2 + 4 = 7 sur 5 caractères de référence."""
    ref = une_page([("a", HAUT, "abc"), ("b", BAS, "de")])
    hyp = une_page([("x", HAUT, "abX"), ("y", (0, 45, 100, 55), "wxyz")])
    assert erreurs_region_cer(ref, hyp) == (7, 5)


@DETERMINISTE
@given(
    textes=st.lists(
        st.text(alphabet="abcd", min_size=2, max_size=6), min_size=2, max_size=5
    ),
    perdue=st.integers(0, 4),
    corrompue=st.integers(0, 4),
    ids=st.permutations(["r0", "r1", "r2", "r3", "r4", "h0", "h1", "h2", "h3", "h4"]),
)
def test_m4__une_region_perdue_coute_toute_sa_longueur_une_coquille_un(
    textes: list[str], perdue: int, corrompue: int, ids: list[str]
) -> None:
    """Propriété : sur des régions disjointes, l'hypothèse « une région perdue »
    a pour numérateur la **longueur** du texte perdu (≥ 2), l'hypothèse « une
    coquille » en a 1 : la première n'est jamais mieux notée que la seconde, quels
    que soient les ids (partagés, croisés ou étrangers)."""
    n = len(textes)
    assume(perdue < n and corrompue < n)
    cases = [(10 * i, 0, 10 * i + 8, 8) for i in range(n)]
    ref = une_page([(f"r{i}", cases[i], t) for i, t in enumerate(textes)], 10 * n, 10)

    def hypothese(
        elements: list[tuple[tuple[int, int, int, int], str]],
    ) -> CanonicalLayout:
        return une_page(
            [(ids[k], b, t) for k, (b, t) in enumerate(elements)], 10 * n, 10
        )

    perdre = hypothese([(cases[i], t) for i, t in enumerate(textes) if i != perdue])
    coquille = hypothese(
        [
            (
                cases[i],
                (t[:-1] + ("a" if t[-1] != "a" else "b")) if i == corrompue else t,
            )
            for i, t in enumerate(textes)
        ]
    )
    sans_region, _ = erreurs_region_cer(ref, perdre)
    avec_coquille, longueur = erreurs_region_cer(ref, coquille)
    assert (sans_region, avec_coquille, longueur) == (
        len(textes[perdue]),
        1,
        sum(map(len, textes)),
    )
    assert sans_region > avec_coquille


def _lignes_partagees() -> tuple[CanonicalLayout, CanonicalLayout]:
    """Deux mises en page de systèmes différents dont les **lignes** portent les
    mêmes identifiants (``r1.l1``, ``r2.l1``) par coïncidence."""

    def mise_en_page(texte_haut: str) -> CanonicalLayout:
        return CanonicalLayout(
            pages=(
                LayoutPage(
                    width=100,
                    height=100,
                    regions=(region("r1", HAUT, texte_haut), region("r2", BAS, "beta")),
                    reading_order=("r1", "r2"),
                ),
            )
        )

    return mise_en_page("alpha"), mise_en_page("alphx")


@pytest.mark.parametrize("nom", ["line_identity_cer", "line_identity_coverage"])
def test_m4__line_identity_sans_filiation_n_est_pas_applicable(nom: str) -> None:
    """§ 2.4 a « Héritage », M4 : sans filiation vérifiée des lignes, des lignes
    de même id ne prouvent aucune homologie. Un ``DocContext`` sans filiation
    (le cas par défaut : deux systèmes) rend « non applicable » (``None``) pour
    ``line_identity_cer`` comme pour ``line_identity_coverage``."""
    ref, hyp = _lignes_partagees()
    assert observer(nom, ref, hyp) is None


def test_m4__le_cer_par_region_ignore_les_ids_de_lignes() -> None:
    """Contrepartie (garde, vert avant et après) : ``region_cer`` ne lit pas les
    identifiants de lignes ; ``alphx`` pour ``alpha`` fait une édition sur
    9 caractères, et les deux régions s'apparient par la géométrie."""
    ref, hyp = _lignes_partagees()
    assert erreurs_region_cer(ref, hyp) == (1, 9)
    assert detection(ref, hyp) == (2, 0, 0)
