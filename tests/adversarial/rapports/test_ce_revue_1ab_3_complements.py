"""Tranche 1b — la troisième revue : les points du contrat que les tests rouges
ne couvrent pas (``CONTRATS.md``, « Réponses du 29/11 aux tests rouges de la
troisième revue » : (a), (b), (c)).

Ajoutés avec l'implémentation, jamais en remplacement d'un test rouge : (a) le
macro sur D^M à côté de la colonne « rangs » du tableau détaillé de
``cross_engine`` ; (b) une unité à ``line_outcomes`` absent est ``not_declared`` dans
l'analyse ``decisions`` même si son sidecar porte des classes — et une unité en
échec, qui n'a rien produit à déclarer, ne rend pas son pipeline non déclaré ;
(c) le widget de comparaison embarqué porte l'autre qualité, là où elle diffère,
et sa légende.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from cinoc.domain.usage import LineOutcomes
from cinoc.evaluation.decisions import declared_line_outcomes
from cinoc.evaluation.result import DocumentUsage, ResourceUsage, StepLine
from cinoc.reports.compare_widget import compare_widget
from cinoc.reports.section import SectionContext
from cinoc.reports.sections.cross_engine import CrossEngineSection
from tests.adversarial.applicabilite_echecs._kit import pipeline, step
from tests.adversarial.applicabilite_echecs._kit_revue import (
    macro_sur_support,
    run_pipeline_mixte,
    support_commun,
    texte_visible,
)
from tests.adversarial.rapports.test_ce_revue_1ab_3_rapport import (
    REFS_B1,
    _json,
    _run_b1,
    _run_compare,
)

LANGUES = ("fr", "en")


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("politique", ["exclude", "empty_page"])
def test_a__le_tableau_detaille_ecrit_le_macro_sur_dm_a_cote_des_rangs(
    tmp_path: Path, politique: str, lang: str
) -> None:
    """(a) (« s'applique aussi au tableau détaillé de ``cross_engine`` : à côté de la
    colonne « rangs », le macro sur D^M ») : la ligne de chaque pipeline du tableau
    des rangs porte son CER macro exact sur D^M (oracle ``Fraction``), et l'en-tête
    de la colonne en dit la taille."""
    result = _run_b1(tmp_path, politique, "AB")
    data = _json(result)
    qualite = "conditionnelle" if politique == "exclude" else "operationnelle"
    dm = support_commun(data, "texte", REFS_B1, qualite, ["A", "B"], macro=True)
    html = CrossEngineSection().render(result, SectionContext(lang=lang))
    assert html is not None
    (tableau,) = [
        t
        for t in re.findall(r"<table\b.*?</table>", html, re.DOTALL)
        if re.search(r"rang moyen|mean rank", t)
    ]
    lignes = [
        texte_visible(bloc) for bloc in re.findall(r"<tr\b.*?</tr>", tableau, re.DOTALL)
    ]
    entete = lignes[0]
    assert re.search(rf"\bn={len(dm)}\b", entete), f"taille de D^M absente : {entete}"
    assert re.search(r"macro", entete, re.IGNORECASE), f"colonne macro : {entete}"
    for nom in ("A", "B"):
        attendu = macro_sur_support(data, nom, "texte", REFS_B1, qualite, dm)
        assert attendu is not None
        (ligne,) = [t for t in lignes[1:] if re.match(rf"{nom}\b", t)]
        montre = f"{attendu:.4f}".replace(".", "," if lang == "fr" else ".")
        assert montre in ligne, f"{nom} : macro {montre} absent de « {ligne} »"


@pytest.mark.parametrize("sidecar_d2_sans_classe", [True, False])
def test_b__l_analyse_decisions_suit_la_declaration_de_l_executeur(
    tmp_path: Path, sidecar_d2_sans_classe: bool
) -> None:
    """(b) (« quand le ``line_outcomes`` d'une unité est absent, l'unité est
    ``not_declared`` **partout**, analyse ``decisions`` comprise, même si son sidecar
    porte des classes ») : ``d2`` ne déclare aucune issue ; qu'elle ait un sidecar à
    l'ancienne forme ou classé, la ligne du pipeline est ``not_declared`` et ne
    porte aucun compte."""
    result = run_pipeline_mixte(tmp_path, ["decisions"], sidecar_d2_sans_classe)
    lignes: list[dict[str, Any]] = []
    for analyse in json.loads(result.model_dump_json())["analyses"]:
        if analyse["payload"]["kind"] == "decisions":
            lignes.extend(analyse["payload"]["pipelines"])
    (ligne,) = lignes
    assert ligne["status"] == "not_declared"
    assert [ligne[c] for c in ("n_lines", "corrected", "abstained")] == [None] * 3
    assert not ligne["samples"]


def _unite(document: str, outcome: str, issues: LineOutcomes | None) -> DocumentUsage:
    """Une ligne d'exécution dont l'étape ``corr`` déclare (ou non) ses issues de
    lignes : elles vivent dans le record de l'étape (K3), ``line_outcomes`` de
    l'unité en est la somme."""
    reason = "engine" if outcome == "failed" else None
    return DocumentUsage(
        document_id=document,
        pipeline="P",
        usage=ResourceUsage(),
        outcome=outcome,  # type: ignore[arg-type]
        reason=reason,
        steps=(
            StepLine(
                step_id="corr",
                outcome=outcome,  # type: ignore[arg-type]
                reason=reason,
                usage=ResourceUsage(),
                served_models=(),
                line_outcomes=issues,
                reread=False,
                produced_in=("ce", 0),
            ),
        ),
    )


def test_b__une_unite_en_echec_ne_rend_pas_son_pipeline_non_declare() -> None:
    """(b), borne : une unité en échec n'a rien produit à déclarer ; son échec est
    publié par son issue (``failed``), pas par un ``not_declared`` qui effacerait les
    comptes des autres unités. Une unité **produite** sans déclaration, elle, rend
    le pipeline non déclaré."""
    ok = LineOutcomes(corrected=2, abstained=1)
    unites = {
        ("P", "d1"): _unite("d1", "ok", ok),
        ("P", "d2"): _unite("d2", "failed", None),
    }
    chaine = pipeline("P", step("corr", "ce_corr"))
    assert declared_line_outcomes(chaine, unites) == (ok, "declared")
    unites[("P", "d3")] = _unite("d3", "ok", None)
    assert declared_line_outcomes(chaine, unites) == (None, "not_declared")


@pytest.mark.parametrize("lang", LANGUES)
def test_c__le_widget_porte_l_autre_qualite_et_sa_legende(
    tmp_path: Path, lang: str
) -> None:
    """(c) (« vaut aussi pour le widget de comparaison embarqué ; la légende réutilise
    ``other_quality_legend`` ») : le bloc de données inerte du widget porte, pour le
    pipeline dont les deux qualités diffèrent, la valeur de l'autre qualité et sa
    couverture ; le nom de chaque qualité et la légende de chaque politique (dans la
    langue du rapport) y sont aussi."""
    for politique in ("exclude", "empty_page"):
        (tmp_path / politique).mkdir()
        result = _run_compare(tmp_path / politique, politique, 0)
        html = str(compare_widget(result, lang))
        (brut,) = re.findall(
            r'<script id="cinoc-compare-data" type="application/json">(.*?)</script>',
            html,
            re.DOTALL,
        )
        donnees = json.loads(brut)
        (entree,) = result.pipelines
        autre = result.other_aggregate(entree)
        cer = next(s for s in autre if s.metric == "cer")
        assert donnees["other_quality"] == {
            "A · texte": {
                "value": cer.value,
                "support": cer.support,
                "expected": cer.expected,
            }
        }
        conditionnelle, operationnelle = (
            ("conditionnelle", "opérationnelle")
            if lang == "fr"
            else ("conditional", "operational")
        )
        assert donnees["qualities"] == {
            "exclude": conditionnelle,
            "empty_page": operationnelle,
        }
        principale, secondaire = (
            (conditionnelle, operationnelle)
            if politique == "exclude"
            else (operationnelle, conditionnelle)
        )
        legende = donnees["legends"][politique]
        assert principale in legende and secondaire in legende
        assert "<" not in legende, "la légende est du texte, pas du HTML"


def test_c__le_widget_n_ajoute_rien_quand_les_deux_qualites_coincident(
    tmp_path: Path,
) -> None:
    """(c) : sans unité en échec ni partielle, les deux qualités coïncident : aucun
    second chiffre dans les données du widget (« sans second chiffre, les deux
    qualités sont égales »)."""
    from tests.adversarial.rapports.test_ce_revue_1ab_3_rapport import (
        _hors_vue_deux_vues,
    )

    result = _hors_vue_deux_vues(tmp_path, "exclude")
    html = str(compare_widget(result))
    (brut,) = re.findall(
        r'<script id="cinoc-compare-data" type="application/json">(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert "Qdans · corrige" in json.loads(brut)["cer"]
    assert json.loads(brut)["other_quality"].get("Qdans · corrige") is None
