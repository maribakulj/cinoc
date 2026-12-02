"""Tranche 4 · ce que la tranche supprime (§ 2.4, tableau « Supprime »).

``_greedy_pairs``, ``_true_positives``, la correspondance « id d'abord »,
``_ids_partages``, la branche id de ``_ordres``, ``_identified_boxes``,
``_region_texts`` global, une projection, ``_judge``, ``align_entities`` glouton,
l'IoU relative flottante.

Des gardes de **forme** (inspection du code par l'AST : le symbole existe-t-il
encore ?) pour ce qui est un nom que le contrat donne, et de **comportement** pour
ce qui est une conduite — la correspondance « id d'abord », la branche id de
``_ordres``, l'IoU flottante, les deux projections, le ``_region_texts`` global
y sont gardés par les tests d'``optimum``, d'``ordre_partiel`` et de
``projection``, dont chacun cite la suppression qu'il verrouille ; le seul
comportement redit ici est celui qu'aucun autre ne nomme : des ids partagés dont
la géométrie ne se recouvre pas ne font **aucune** paire.

Non écrit en AST (§ 2.4 d : « gardée par le comportement ») : « IoU relative
flottante ». Le contrat ne dit pas
comment l'implémentation écrira l'exacte (``Fraction(x0, width)``,
``Fraction(x0) / width``, entiers dans un repère commun) ; une garde par AST
d'une division par la largeur interdirait des écritures exactes. La conduite — le
seuil ``2·|∩| ≥ |∪|`` indépendant de la largeur de page — est gardée par
``test_ce_tranche_4_optimum`` (balayage des largeurs, grands entiers).
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

import cinoc
from tests.adversarial.correspondance._correspondance import (
    detection,
    erreurs_region_cer,
    une_page,
)

pytestmark = pytest.mark.tranche("4")

RACINE = Path(next(iter(cinoc.__path__))).resolve()


def _noms() -> Iterator[tuple[str, str, int]]:
    """Tout nom défini ou lu dans ``cinoc`` : ``(nom, fichier, ligne)``."""
    for chemin in sorted(RACINE.rglob("*.py")):
        arbre = ast.parse(chemin.read_text("utf-8"), filename=str(chemin))
        ou = str(chemin.relative_to(RACINE.parent))
        for noeud in ast.walk(arbre):
            for nom in (
                getattr(noeud, "id", None),
                getattr(noeud, "attr", None),
                getattr(noeud, "name", None),
                getattr(noeud, "arg", None),
            ):
                if isinstance(nom, str):
                    yield nom, ou, getattr(noeud, "lineno", 0)
            if isinstance(noeud, ast.ImportFrom):
                for alias in noeud.names:
                    yield alias.name, ou, noeud.lineno


SUPPRIMES = {
    "_greedy_pairs": "appariement glouton des boîtes",
    "_true_positives": "comptage des paires du glouton",
    "_ids_partages": "déclencheur de « id d'abord » et de la branche id de `_ordres`",
    "_identified_boxes": "boîtes relatives flottantes avec leur id (entrée du glouton)",
    "_region_texts": "{id: texte} global : écrase les ids répétés d'une page à l'autre",
    "_judge": "jugement d'un jeton de calibration par multi-ensemble de mots (O3)",
    "align_entities": "appariement glouton des empans NER",
}


@pytest.mark.parametrize("symbole", sorted(SUPPRIMES))
def test_supprime__le_symbole_n_existe_plus(symbole: str) -> None:
    """§ 2.4 « Supprime » : le symbole nommé par le paramètre n'est plus défini ni
    lu nulle part dans ``cinoc`` (``SUPPRIMES`` dit le rôle qu'il tenait). Un
    symbole qui change de nom sans changer de rôle ne passe pas les tests de
    comportement ; ici seul le **nom** est gardé."""
    restes = sorted({f"{ou}:{ligne}" for nom, ou, ligne in _noms() if nom == symbole})
    assert not restes, f"{symbole!r} survit ({SUPPRIMES[symbole]}) : {restes}"


@pytest.mark.parametrize(
    "fichier", ["evaluation/projectors.py", "adapters/layout/to_text.py"]
)
def test_supprime__une_seule_projection_ni_le_projecteur_ni_l_etape_ne_lisent_l_ordre(
    fichier: str,
) -> None:
    """§ 2.4 « Autres » et « Supprime : une projection » : ``formats.layout_text``
    est l'unique projection ; ni le projecteur de vue (``evaluation/projectors``)
    ni l'étape ``projection`` des recettes (``adapters/layout/to_text``) ne
    relisent ``reading_order`` pour linéariser — ils délèguent. (Les tests de
    ``projection`` gardent la conduite : un seul texte pour une même mise en page.)"""
    chemin = RACINE / fichier
    arbre = ast.parse(chemin.read_text("utf-8"), filename=str(chemin))
    lectures = sorted(
        noeud.lineno
        for noeud in ast.walk(arbre)
        if isinstance(noeud, ast.Attribute) and noeud.attr == "reading_order"
    )
    assert not lectures, (
        f"{fichier} linéarise encore l'ordre de lecture (lignes {lectures})"
    )


def test_supprime__des_ids_partages_sans_geometrie_commune_ne_font_aucune_paire() -> (
    None
):
    """Correspondance « id d'abord » : la VT et l'hypothèse nomment toutes deux leur
    région « r1 » — mais l'une est en haut à gauche et l'autre en bas à droite,
    sans aucun recouvrement. Un id n'est pas une preuve d'homologie : aucune paire
    (``tp = 0``), le texte de la VT compte en suppressions et celui de
    l'hypothèse en insertions : (5 + 5) / 5 = 2."""
    ref = une_page([("r1", (0, 0, 40, 40), "alpha")])
    hyp = une_page([("r1", (60, 60, 100, 100), "alpha")])
    assert detection(ref, hyp) == (0, 1, 1)
    assert erreurs_region_cer(ref, hyp) == (10, 5)
