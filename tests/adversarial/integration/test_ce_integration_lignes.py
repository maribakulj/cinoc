"""Intégration · M1 : ``line_identity_*`` et le niveau texte déclaré (§ 5, 02/12).

« Le niveau texte est **déclaré** pour elles comme pour ``region_cer`` (§ 2.4 d) ;
sous filiation des lignes, une sortie dont le niveau texte est présent et qui perd
toutes ses lignes les perd toutes (numérateur = toute la longueur de la VT), elle ne
sort jamais des attendus. » Scripts : ``ce_line_identity_page_vide.py`` (unitaire),
``ce_line_identity_bout_en_bout.py``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.domain.layout import CanonicalLayout, LayoutPage, Line, Region
from cinoc.evaluation.context import DocContext
from tests.adversarial.correspondance._correspondance import (
    T,
    brique_layout,
    chaine_filiale,
    metrique,
    monter,
    transformation,
)
from tests.adversarial.correspondance.test_ce_tranche_4_filiation import VT

pytestmark = pytest.mark.tranche("integration")


def _page(*lignes: tuple[str, str]) -> CanonicalLayout:
    return CanonicalLayout(
        pages=(
            LayoutPage(
                regions=(
                    Region(
                        id="R1",
                        lines=tuple(Line(id=i, text=t) for i, t in lignes),
                    ),
                ),
            ),
        )
    )


REFERENCE = _page(("L1", "alpha"), ("L2", "beta"))
SANS_LIGNES = CanonicalLayout(pages=(LayoutPage(regions=(Region(id="R1", lines=()),)),))
PAGE_VIDE = CanonicalLayout(pages=(LayoutPage(regions=()),))


@pytest.mark.parametrize(
    "hypothese", [SANS_LIGNES, PAGE_VIDE], ids=["region_sans_lignes", "page_vide"]
)
def test_m1__sortie_complete_sans_aucune_ligne_les_perd_toutes(
    hypothese: CanonicalLayout,
) -> None:
    """Sous filiation, niveau texte **présent** (déclaré) : une région sans ligne ou
    une page vide perd les deux lignes de la VT (« alpha » + « beta » : 9
    caractères). ``line_identity_cer`` = 9 sur 9 (aujourd'hui : non applicable, la
    sortie sort des attendus) et ``line_identity_coverage`` = 0 sur 2."""
    contexte = DocContext(
        document_id="d",
        reference=REFERENCE,
        hypothesis=hypothese,
        inherited=True,
        layout_text_level="present",
    )
    cer = metrique("line_identity_cer").fn(contexte)
    assert cer is not None, (
        "line_identity_cer non applicable : la sortie sort des attendus"
    )
    assert (cer.stat.errors, cer.stat.reference_length) == (9, 9)  # type: ignore[union-attr]
    couverture = metrique("line_identity_coverage").fn(contexte)
    assert couverture is not None
    assert (couverture.stat.count, couverture.stat.total) == (0, 2)  # type: ignore[union-attr]


def test_m1__une_coquille_reste_notee_temoin() -> None:
    """Témoin (vert avant et après) : une ligne mal transcrite est notée (1 sur 9)."""
    contexte = DocContext(
        document_id="d",
        reference=REFERENCE,
        hypothesis=_page(("L1", "alphx"), ("L2", "beta")),
        inherited=True,
        layout_text_level="present",
    )
    cer = metrique("line_identity_cer").fn(contexte)
    assert cer is not None
    assert (cer.stat.errors, cer.stat.reference_length) == (1, 9)  # type: ignore[union-attr]


def _sans_lignes(layout: CanonicalLayout) -> CanonicalLayout:
    pages = []
    for p in layout.pages:
        regions = tuple(r.model_copy(update={"lines": ()}) for r in p.regions)
        pages.append(p.model_copy(update={"regions": regions}))
    return layout.model_copy(update={"pages": tuple(pages)})


def test_m1__bout_en_bout_une_brique_filiale_qui_perd_ses_lignes(
    tmp_path: Path,
) -> None:
    """Run réel : ``alto_source`` puis une brique ``preserves_region_ids`` qui rend
    une mise en page **complète** (issue ``ok``, niveau texte présent) dont toutes les
    régions ont perdu leurs lignes. ``line_identity_cer`` est applicable et vaut
    25 sur 25 (toute la VT) ; la couverture dit 0 ligne sur 2 ; l'agrégat compte
    l'unité parmi ses attendus (``expected`` = ``support`` = 1, valeur 1,0) — comme
    ``region_cer``."""
    brique = brique_layout(
        "ce_lignes_perdues",
        transformation(_sans_lignes),
        entree=T.LAYOUT,
        declare=True,
    )
    campagne = monter(
        tmp_path,
        verite=VT,
        pipeline_=chaine_filiale(brique),
        briques=[brique],
        metriques=("line_identity_cer", "line_identity_coverage", "region_cer"),
    )
    cer = campagne.score("line_identity_cer")
    assert cer.applicability == "applicable", cer.model_dump_json()
    assert cer.stat is not None
    assert (cer.stat.errors, cer.stat.reference_length) == (25, 25)  # type: ignore[union-attr]
    couverture = campagne.score("line_identity_coverage")
    assert couverture.stat is not None, couverture.model_dump_json()
    assert (couverture.stat.count, couverture.stat.total) == (0, 2)  # type: ignore[union-attr]
    (pipeline,) = campagne.resultat.pipelines
    agregat = next(
        a for a in pipeline.conditional_aggregate if a.metric == "line_identity_cer"
    )
    assert (agregat.expected, agregat.support, agregat.value) == (1, 1, 1.0)
