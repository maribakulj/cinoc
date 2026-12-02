"""Intégration · M2 : « publié veut dire affiché » vaut pour les qualificatifs
(§ 5, 02/12).

« Le rapport montre, pour une vue dont des observations sont non applicables, le
motif (``not_in_view`` / ``level_absent``) et les qualificatifs
(``unlocalized_reference``, ``unlocalized_hypothesis``, ``order_by_id``) avec leur
nombre par pipeline. Une vue entièrement non applicable reste visible avec ce
motif. »

Entrée : le ``RunResult`` v8 commité de la campagne de référence
(``campaigns/2026-11-26-reference/v8/bnl-structure.run_result.json`` : une vue
« structure » dont **aucune** observation n'est applicable ; 37 documents ; trois
pipelines, E1, E3 et E4, portent ``unlocalized_reference`` sur chacun). Ce JSON a été
écrit avant ``level_absent`` : un second test en fait la lecture que le code final
produirait (``level_absent`` pour les pipelines à VT non localisée). Le balisage du
rapport n'est pas fixé : les tests cherchent, dans le texte **visible**, un élément
court qui regroupe le pipeline, le motif ou le qualificatif et son nombre.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cinoc.app.results import load_run_result
from cinoc.reports.renderer import default_report_renderer
from tests.adversarial.applicabilite_echecs._kit import T
from tests.adversarial.correspondance._correspondance import (
    exiger_order_group,
    mise_en_page,
    mise_en_page_json,
    monter_projection,
    page,
    region,
)
from tests.adversarial.etape._etape import Brique, etape, pipeline
from tests.adversarial.integration._integration import (
    RACINE,
    elements_courts,
    exiger_level_absent,
    un_element_porte,
)

pytestmark = pytest.mark.tranche("integration")

JSON_V8 = (
    RACINE
    / "campaigns"
    / "2026-11-26-reference"
    / "v8"
    / "bnl-structure.run_result.json"
)
AVEC_QUALIFICATIFS = ("E1", "E3", "E4")
SANS_LAYOUT = ("E0", "E5")
#: Le nombre de documents (37) ou de scores de métriques portant le qualificatif
#: (37 documents × 7 métriques) : « leur nombre par pipeline » ne dit pas lequel.
COMPTES = r"\b(37|259)\b"


def _rendre(resultat, langue: str) -> list[str]:  # type: ignore[no-untyped-def]
    return elements_courts(default_report_renderer().render(resultat, lang=langue))


@pytest.mark.parametrize("langue", ["fr", "en"])
def test_rapport__une_vue_entierement_non_applicable_reste_visible_avec_son_motif(
    langue: str,
) -> None:
    """Dans le JSON v8 de structure, la vue « structure » n'a **aucune** observation
    applicable. Le rapport l'affiche tout de même : un élément nomme la vue, et
    chaque pipeline y porte **son** motif — ``not_in_view`` pour E0 et E5 (aucune
    mise en page), ``level_absent`` pour E1, E3 et E4 (VT non localisée). Le JSON
    v8 est la réévaluation sous le code final (§ 5, passe de clôture), qui
    distingue les deux ; le premier JSON v8, évalué avant ``level_absent``, les
    confondait."""
    elements = _rendre(load_run_result(JSON_V8), langue)
    assert un_element_porte(elements, r"\bstructure\b", "level_absent"), (
        "aucun élément du rapport ne porte la vue « structure » avec son motif"
    )
    for pipeline_ in SANS_LAYOUT:
        assert un_element_porte(elements, rf"\b{pipeline_}\b", "not_in_view"), pipeline_
    for pipeline_ in AVEC_QUALIFICATIFS:
        assert un_element_porte(elements, rf"\b{pipeline_}\b", "level_absent"), (
            pipeline_
        )
        assert not un_element_porte(elements, rf"\b{pipeline_}\b", "not_in_view"), (
            f"{pipeline_} : rend une mise en page, jamais « not_in_view »"
        )


@pytest.mark.parametrize("langue", ["fr", "en"])
def test_rapport__les_qualificatifs_sont_affiches_avec_leur_nombre_par_pipeline(
    langue: str,
) -> None:
    """E1, E3 et E4 portent ``unlocalized_reference`` sur 37 documents : le rapport
    affiche, pour **chacun**, le qualificatif et son nombre. Les pipelines E0 et E5
    (sans mise en page) n'en portent aucun."""
    elements = _rendre(load_run_result(JSON_V8), langue)
    for pipeline_ in AVEC_QUALIFICATIFS:
        assert un_element_porte(
            elements, rf"\b{pipeline_}\b", "unlocalized_reference", COMPTES
        ), f"{pipeline_} : qualificatif et nombre non affichés"
    for pipeline_ in SANS_LAYOUT:
        assert not un_element_porte(elements, rf"\b{pipeline_}\b", "unlocalized_")


def test_rapport__le_motif_level_absent_est_affiche(tmp_path: Path) -> None:
    """Le même JSON, lu comme le code final le produit : les pipelines dont la VT
    n'est pas localisée (E1, E3, E4) portent ``level_absent`` et non ``not_in_view``
    (qui reste celui de E0 et E5, sans mise en page). Le rapport affiche les deux
    motifs, chacun avec son pipeline."""
    exiger_level_absent()
    donnees = json.loads(JSON_V8.read_text(encoding="utf-8"))
    for document in donnees["documents"]:
        for score in document["scores"]:
            if score["applicability"] == "not_in_view" and score.get("qualifiers"):
                score["applicability"] = "level_absent"
    modifie = tmp_path / "structure_level_absent.run_result.json"
    modifie.write_text(json.dumps(donnees), encoding="utf-8")
    elements = _rendre(load_run_result(modifie), "fr")
    for pipeline_ in AVEC_QUALIFICATIFS:
        assert un_element_porte(elements, rf"\b{pipeline_}\b", "level_absent"), (
            pipeline_
        )
    for pipeline_ in SANS_LAYOUT:
        assert un_element_porte(elements, rf"\b{pipeline_}\b", "not_in_view"), pipeline_


@pytest.mark.parametrize("langue", ["fr", "en"])
def test_rapport__order_by_id_est_affiche_avec_son_pipeline(
    tmp_path: Path, langue: str
) -> None:
    """Un run réel dont la VT range un membre sans géométrie d'un groupe non ordonné
    par id : le ``MetricScore`` du CER porte ``order_by_id`` ; le rapport l'affiche,
    avec le pipeline et le nombre (1 document)."""
    OrderGroup = exiger_order_group()
    verite = mise_en_page(
        page(
            [
                region("m1", (0, 0, 40, 10), "alpha"),
                region("m2", None, "beta"),
            ],
            100,
            100,
            (OrderGroup(ordered=False, members=("m1", "m2")),),
        )
    )
    brique = Brique(
        name="ce_texte",
        contenu=lambda _a: "alpha\nbeta",
        in_type=T.IMAGE,
        out_type=T.RAW_TEXT,
    )
    resultat = monter_projection(
        tmp_path,
        verite=mise_en_page_json(verite),
        pipeline_=pipeline("Pipeline-OBI", etape("s", brique)),
        briques=[brique],
        profils=["keep_line_breaks"],
    )
    elements = _rendre(resultat, langue)
    assert un_element_porte(elements, r"Pipeline-OBI", "order_by_id", r"\b1\b"), (
        "le qualificatif order_by_id n'est pas affiché par le rapport"
    )
