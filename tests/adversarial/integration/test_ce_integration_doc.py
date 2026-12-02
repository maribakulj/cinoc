"""Intégration · limites écrites et code sans consommateur (§ 5, 02/12).

- « Limites écrites dans la doc produit (``docs/guide.md``, section « Limites
  connues ») » : ``dlopen`` (O4), blocs composés jumeaux, composante dense (52 s à
  300 × 300, chiffre mesuré à ``de98c5f`` ; 3,4 s après le départage par rangs),
  SF macro exact (≈ 1,3 s à 500 unités, 6 s à 2 000), intégrité ≠ authenticité ;
- « Pas de consommateur : ``PageMatch.matched_refs`` est retiré ».

Le guide est écrit en anglais : la section est reconnue sous son titre contractuel
(« Limites connues ») ou sa traduction (« Known limits » / « Known limitations »),
et chaque limite par ses mots-clés dans l'une ou l'autre langue (question remontée :
la langue du titre n'est pas fixée).
"""

from __future__ import annotations

import ast
import re

import pytest

from tests.adversarial.correspondance.test_ce_tranche_4_suppressions import (
    RACINE,
    _noms,
)
from tests.adversarial.integration._integration import RACINE as DEPOT

pytestmark = pytest.mark.tranche("integration")

TITRE = re.compile(r"^#{1,6}\s*(Limites connues|Known limit(?:s|ations)?)\b.*$", re.M)


def _section() -> str:
    guide = (DEPOT / "docs" / "guide.md").read_text(encoding="utf-8")
    debut = TITRE.search(guide)
    assert debut is not None, "docs/guide.md n'a pas de section « Limites connues »"
    niveau = len(debut.group(0)) - len(debut.group(0).lstrip("#"))
    reste = guide[debut.end() :]
    fin = re.search(rf"^#{{1,{niveau}}}\s", reste, re.M)
    return reste[: fin.start()] if fin else reste


LIMITES = {
    "dlopen (O4)": [r"dlopen"],
    "blocs composés jumeaux": [r"jumeaux|twin"],
    "composante dense (52 s → 3,4 s à 300 × 300)": [r"300", r"\b52\b", r"3[.,]4"],
    "SF macro exact (≈ 1,3 s à 500, 6 s à 2 000)": [
        r"1[.,]3",
        r"\b500\b",
        r"\b6 ?s\b",
        r"2[  ,.]?000",
    ],
    "intégrité ≠ authenticité": [r"authenticit"],
}


@pytest.mark.parametrize("limite", sorted(LIMITES))
def test_doc__la_section_limites_connues_nomme_la_limite(limite: str) -> None:
    """``docs/guide.md`` a une section « Limites connues » qui écrit cette limite
    (mots-clés, en français ou en anglais)."""
    section = _section()
    manquants = [m for m in LIMITES[limite] if not re.search(m, section, re.I)]
    assert not manquants, f"limite « {limite} » : motifs absents {manquants}"


def test_supprime__page_match_matched_refs_n_existe_plus() -> None:
    """``PageMatch.matched_refs`` n'a aucun consommateur : il est retiré (ni défini,
    ni lu nulle part dans ``cinoc``)."""
    restes = sorted(
        {f"{ou}:{ligne}" for nom, ou, ligne in _noms() if nom == "matched_refs"}
    )
    # (les attributs ``ast.Attribute`` sont déjà couverts par ``_noms``)
    for chemin in sorted(RACINE.rglob("*.py")):
        for noeud in ast.walk(ast.parse(chemin.read_text("utf-8"))):
            if isinstance(noeud, ast.Constant) and noeud.value == "matched_refs":
                restes.append(f"{chemin.relative_to(RACINE.parent)}:{noeud.lineno}")
    assert not restes, f"`matched_refs` survit : {restes}"
