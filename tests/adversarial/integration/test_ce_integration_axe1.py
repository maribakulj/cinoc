"""Intégration · vocabulaire de l'axe 1 (§ 5, 02/12) : une valeur, une situation.

``not_in_view`` est une propriété du **pipeline** (aucune étape ne rend un type
candidat de la vue) ; le **niveau absent d'un document** (VT ou sortie non
localisée, niveau texte absent, VT sans le niveau lu) a sa propre valeur,
``level_absent``.

Tests existants que le contrat inverse (non modifiés) : tout test qui attend
``not_in_view`` pour un **document** dont la VT n'est pas localisée ou dont le niveau
texte est absent. Aucun n'a été trouvé dans ``tests/`` : ``test_ce_applicabilite.py``
(ligne 428) et ``test_ce_revue_1ab.py`` (D1) lisent ``not_in_view`` sur un pipeline
sans type candidat, que le contrat conserve.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.domain.layout import CanonicalLayout
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.correspondance import _correspondance as C
from tests.adversarial.etape._etape import Brique, etape, pipeline, texte
from tests.adversarial.integration._integration import (
    exiger_level_absent,
    lancer_vue,
    scores,
)

pytestmark = pytest.mark.tranche("integration")

STRUCTURE = ("region_cer", "region_detection")


def _segmentation(nom: str, layout: CanonicalLayout, niveau: str | None = None):  # type: ignore[no-untyped-def]
    brique = C.brique_layout(
        nom,
        lambda _a: C.mise_en_page_json(layout),
        entree=T.IMAGE,
        layout_text_level=niveau,
    )
    return brique, C.chaine_independante(brique, nom=f"p_{nom}")


LOCALISEE = C.mise_en_page(
    C.page(
        [
            C.region("r1", (0, 0, 100, 40), "un deux"),
            C.region("r2", (0, 50, 100, 90), "trois"),
        ]
    )
)
NON_LOCALISEE = C.mise_en_page(
    C.page([C.region("r1", None, "un deux"), C.region("r2", None, "trois")])
)


def test_axe1__une_vt_non_localisee_est_level_absent() -> None:
    """Une VT dont aucune région n'est localisée : les métriques de structure sont
    non applicables **pour ce document** — ``level_absent``, et non ``not_in_view``
    (qui dirait que le pipeline ne produit pas de mise en page)."""
    exiger_level_absent()
    import tempfile

    brique, chaine = _segmentation("ce_vt_non_localisee", NON_LOCALISEE)
    resultat = lancer_vue(
        Path(tempfile.mkdtemp()),
        pipelines=[chaine],
        briques=[brique],
        verite=C.mise_en_page_json(NON_LOCALISEE),
    )
    obtenus = {nom: s.applicability for nom, s in scores(resultat, chaine.name).items()}
    assert obtenus == dict.fromkeys(STRUCTURE, "level_absent"), obtenus


def test_axe1__un_niveau_texte_absent_est_level_absent(tmp_path: Path) -> None:
    """Un segmenteur déclaré (``layout_text_level = "absent"``) : ``region_cer`` est
    non applicable pour ce document — ``level_absent`` ; ``region_detection``, qui
    n'a pas besoin de texte, reste applicable."""
    exiger_level_absent()
    brique, chaine = _segmentation("ce_segmenteur", LOCALISEE, "absent")
    resultat = lancer_vue(
        tmp_path,
        pipelines=[chaine],
        briques=[brique],
        verite=C.mise_en_page_json(LOCALISEE),
    )
    obtenus = scores(resultat, chaine.name)
    assert obtenus["region_cer"].applicability == "level_absent"
    assert obtenus["region_detection"].applicability == "applicable"


def test_axe1__un_pipeline_sans_type_candidat_reste_not_in_view(tmp_path: Path) -> None:
    """``not_in_view`` reste la propriété du **pipeline** : ici un pipeline qui ne
    rend que du texte, sous une vue dont le seul candidat est une mise en page ; son
    document est ``not_in_view`` et n'est **pas** ``level_absent``. L'autre pipeline,
    qui rend une mise en page localisée, est applicable (garde : vert avant et
    après le correctif pour ``not_in_view``)."""
    brique_layout, chaine = _segmentation("ce_layout", LOCALISEE)
    brique_texte = Brique(
        name="ce_texte",
        contenu=texte("un deux trois"),
        in_type=T.IMAGE,
        out_type=T.RAW_TEXT,
    )
    resultat = lancer_vue(
        tmp_path,
        pipelines=[chaine, pipeline("p_texte", etape("lecture", brique_texte))],
        briques=[brique_layout, brique_texte],
        verite=C.mise_en_page_json(LOCALISEE),
    )
    texte_seul = scores(resultat, "p_texte")
    assert {s.applicability for s in texte_seul.values()} == {"not_in_view"}
    assert (
        scores(resultat, chaine.name)["region_detection"].applicability == "applicable"
    )
