"""Tranche I · A10 : l'inférence ne dépend pas de l'ordre des documents de la spec
(``CONTRATS.md`` § 3 A10, § 2.1 d « avant tout tirage, les documents sont triés
par id »).

Constaté sur l'ancien IC : ``micro_ratio_ci`` donne [0,0953 ; 0,7596] ou [0,1032 ;
0,7403] selon l'ordre des lignes, la graine étant fixée. Pour SF (et pour les
rangs) : p et IC sont **identiques au bit près** quand on permute l'ordre des
documents, que SF énumère ses échanges (2^n ≤ 2^16) ou les tire (triés par id).
Ce sont des propriétés (profil Hypothesis déterministe, sans réduction : chaque
exemple monte deux runs).
"""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests.adversarial.inference._inference import (
    MM,
    PROFIL_RUN,
    analyse_de_rangs,
    enregistrement,
    jeu_cer,
    monter,
    vue_texte,
)

pytestmark = pytest.mark.tranche("I")

PAIRE = ("A", "B")


def _permutation(n: int) -> st.SearchStrategy[list[int]]:
    return st.permutations(range(n))


@settings(PROFIL_RUN, max_examples=10)
@given(st.integers(0, 10_000), _permutation(9))
def test_sf__invariant_par_ordre_des_documents_en_enumeration(
    tmp_path_factory: pytest.TempPathFactory, graine: int, ordre: list[int]
) -> None:
    """A10 (P) : neuf unités (2^9 échanges énumérés) : p et IC de SF, micro et
    macro, sont égaux **au bit près** pour deux ordres de documents."""
    docs = jeu_cer(graine, 9, ecart=0.02)
    racine = tmp_path_factory.mktemp("enumeration")
    vues = []
    for k, ordre_spec in enumerate((list(range(9)), ordre)):
        resultat = monter(racine / str(k), docs, PAIRE, ordre_spec=ordre_spec).executer(
            vue_texte("cer"), tout_declarer=MM
        )
        vues.append(
            [
                (r.p(), r.ic())
                for r in (
                    enregistrement(resultat, "v", "cer", e, *PAIRE)
                    for e in ("micro", "macro")
                )
            ]
        )
    assert vues[0] == vues[1]


@settings(PROFIL_RUN, max_examples=6)
@given(st.integers(0, 10_000), _permutation(20))
def test_sf__invariant_par_ordre_des_documents_en_tirages(
    tmp_path_factory: pytest.TempPathFactory, graine: int, ordre: list[int]
) -> None:
    """A10 (P), « en tirages triés par id » : vingt unités (2^20 > 2^16 : SF tire
    ses échanges, graine déclarée) : p et IC sont égaux au bit près pour deux
    ordres des documents dans la spec, parce que les unités sont triées par id
    avant tout tirage."""
    docs = jeu_cer(graine, 20, ecart=0.02)
    racine = tmp_path_factory.mktemp("tirages")
    vues = []
    for k, ordre_spec in enumerate((list(range(20)), ordre)):
        resultat = monter(racine / str(k), docs, PAIRE, ordre_spec=ordre_spec).executer(
            vue_texte("cer"), tout_declarer=MM
        )
        vues.append(
            [
                (r.p(), r.ic())
                for r in (
                    enregistrement(resultat, "v", "cer", e, *PAIRE)
                    for e in ("micro", "macro")
                )
            ]
        )
    assert vues[0] == vues[1]


@settings(PROFIL_RUN, max_examples=10)
@given(st.integers(0, 10_000), _permutation(12))
def test_rangs__wilcoxon_invariant_par_ordre_des_documents(
    tmp_path_factory: pytest.TempPathFactory, graine: int, ordre: list[int]
) -> None:
    """A10 (P), « et des rangs » : la p de la permutation exacte des rangs ne
    dépend pas de l'ordre des documents. **Vert dès aujourd'hui** (le Wilcoxon
    actuel est déterministe) : garde pour que la réécriture des rangs le reste."""
    docs = jeu_cer(graine, 12, ecart=0.02)
    racine = tmp_path_factory.mktemp("rangs")
    p = [
        analyse_de_rangs(
            monter(racine / str(k), docs, PAIRE, ordre_spec=o).executer(
                vue_texte("cer"), analyses=None
            ),
            "v",
            "cer",
            PAIRE,
        ).p()
        for k, o in enumerate((list(range(12)), ordre))
    ]
    assert p[0] == p[1]
