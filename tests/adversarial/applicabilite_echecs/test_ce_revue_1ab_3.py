"""Tranche 1b — la troisième revue indépendante de 1a + 1b.

Révision n° 7 de ``CONTRATS.md``, puce « Après la troisième validation (29/11 ;
B1-B3, m1-m5) », points (a) à (f). Chaque test traduit **une** précision, citée en
docstring avec son défaut ; les contre-exemples sont ceux de ``revue-1ab-3/``
(``n4_support_test``, ``n3_mixte``, ``shim_ancien_v7``, ``n9_surfaces``,
``q8_hors_vue``). Les points qui se lisent **dans un rapport ou un CSV** (B1, B3,
m3, le source de ``compare.js``) sont dans
``tests/adversarial/rapports/test_ce_revue_1ab_3_rapport.py``.

Ce module couvre : (b) B2, les issues de lignes d'un pipeline dont une unité ne
déclare rien (côté données) ; (d) m2, ``PipelineDecisions.status`` obligatoire et
le refus d'un v7 sans ``status`` ; (f) m1 (plus de « cas complets » dans les
textes livrés), m4 (le refus N1 lève ``RunSpecError``), m5 (un ``schema_version``
qui n'est pas un entier), et le retrait des booléens ``significant``.

Ce que ce module ne teste pas, et pourquoi : (a) la moitié « Δ micro sur D^μ » de B1
n'a pas de consommateur en 1b (le test SF du Δ micro est de la tranche I : il n'y a
encore, à côté d'une valeur, que des tests de rangs) ; (d) « les fichiers de la
campagne sont régénérés par le code fusionné » est une opération, pas une
propriété du code (les fichiers v7 actuels n'ont d'ailleurs aucune analyse de
décisions).
"""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from cinoc.app import RunSpecError, load_run_spec
from cinoc.app.results import RunResultError, load_run_result
from cinoc.domain.errors import CinocError
from cinoc.evaluation.analysis import PipelineDecisions
from cinoc.evaluation.longitudinal import PettittResult, TrendResult
from cinoc.evaluation.result import RunResult

from ._kit_revue import (
    ISSUES_DECLAREES,
    run_archive_sans_classes,
    run_decisions,
    run_pipeline_mixte,
)
from .test_ce_revue_1ab_2 import ETAPE_MUETTE, _config, _json_de_run

pytestmark = pytest.mark.tranche("1b")

RACINE = Path(__file__).resolve().parents[3]


def _json(result: RunResult) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(result.model_dump_json())
    return data


def _decisions(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Les lignes de pipeline de l'analyse des décisions, lues dans le JSON."""
    lignes: list[dict[str, Any]] = []
    for analyse in data["analyses"]:
        if analyse["payload"]["kind"] == "decisions":
            lignes.extend(analyse["payload"]["pipelines"])
    return lignes


# --------------------------------------------------------------------------
# (b) B2 : une unité sans issues de lignes déclarées rend le pipeline non déclaré.
# --------------------------------------------------------------------------

#: Les analyses demandées : les défauts, le mode détaillé, l'analyse des décisions.
ANALYSES = {"defaut": None, "toutes": "toutes", "decisions": ["decisions"]}


@pytest.mark.parametrize(
    "sidecar_d2_sans_classe", [True, False], ids=["ancien", "classe"]
)
@pytest.mark.parametrize("analyses", ANALYSES.values(), ids=ANALYSES.keys())
def test_b2__un_pipeline_avec_une_unite_non_declaree_ne_publie_aucun_compte_de_lignes(
    tmp_path: Path, analyses: Any, sidecar_d2_sans_classe: bool
) -> None:
    """B2 (« ``line_outcomes`` **absent** pour une unité (cache de format 3, ou unité
    relue sans déclaration) vaut ``not_declared`` ; un pipeline qui a une telle unité
    ne publie **aucun** compte de lignes, ni dans ``PipelineResult.line_outcomes`` …,
    et ses unités déclarées gardent leurs comptes par unité » ; N3 (b), « un
    pipeline dont une unité au moins est ``not_declared`` l'est au niveau du
    pipeline ») : ``d1`` déclare une correction et une abstention, ``d2`` ne déclare
    aucune issue de ligne — son sidecar est à l'ancienne forme, sans ``line_class``,
    ou bien classé mais jamais déclaré par l'étape. ``PipelineResult.line_outcomes``
    est ``None`` (ni la somme des seules unités déclarées, qui sous-compterait sans
    le dire, ni un zéro) sous les analyses par défaut, ``toutes`` et ``decisions``,
    et ``d1`` garde ses comptes par unité. ``n3_mixte`` (b) et (c) : la ligne du
    pipeline portait ``{corrected: 1, abstained: 1}`` — la moitié des lignes, présentée
    comme celles du pipeline."""
    data = _json(run_pipeline_mixte(tmp_path, analyses, sidecar_d2_sans_classe))
    # Les issues de lignes vivent dans le record de l'étape (K3) : la ligne
    # d'exécution les porte par étape, ``corr`` étant la seule qui en déclare.
    unites = {
        u["document_id"]: next(
            (e["line_outcomes"] for e in u["steps"] if e["step_id"] == "corr"), None
        )
        for u in data["usage"]
    }
    assert unites["d1"] == ISSUES_DECLAREES.model_dump(mode="json"), (
        "contrôle du banc : l'unité déclarée perd ses comptes par unité"
    )
    assert unites["d2"] is None, (
        "contrôle du banc : d2 ne déclare rien"
    )
    (entree,) = data["pipelines"]
    assert entree["line_outcomes"] is None, (
        "un pipeline dont une unité ne déclare pas ses issues de lignes publie des "
        f"comptes (moitié des lignes) : {entree['line_outcomes']}"
    )


# --------------------------------------------------------------------------
# (d) m2 : PipelineDecisions.status est obligatoire.
# --------------------------------------------------------------------------

COMPTES_DECLARES: dict[str, Any] = {
    "n_lines": 3,
    "corrected": 1,
    "review_required": 0,
    "abstained": 2,
}
COMPTES_ABSENTS: dict[str, Any] = {
    "n_lines": None,
    "corrected": None,
    "review_required": None,
    "abstained": None,
}


def test_m2__status_est_obligatoire_et_vaut_declared_ou_not_declared() -> None:
    """m2 (« ``PipelineDecisions.status`` est obligatoire,
    ``Literal["declared", "not_declared"]`` ») : le champ est requis, ses seules
    valeurs sont ``declared`` et ``not_declared`` (pas ``None``), une ligne sans
    ``status`` ou à un autre statut est refusée, et les deux statuts valides se
    construisent. Un statut facultatif laissait lire « absent » comme « déclaré » :
    un JSON d'avant ``not_declared`` se chargeait en silence avec ses comptes."""
    champ = PipelineDecisions.model_fields["status"]
    assert champ.is_required(), "le champ status a une valeur par défaut (facultatif)"
    assert set(get_args(champ.annotation)) == {"declared", "not_declared"}, (
        f"valeurs de status : {champ.annotation}"
    )
    with pytest.raises(ValidationError):
        PipelineDecisions(pipeline="p", **COMPTES_DECLARES)
    with pytest.raises(ValidationError):
        PipelineDecisions(pipeline="p", status="maybe", **COMPTES_DECLARES)  # type: ignore[arg-type]
    declaree = PipelineDecisions(pipeline="p", status="declared", **COMPTES_DECLARES)
    absente = PipelineDecisions(pipeline="p", status="not_declared", **COMPTES_ABSENTS)
    assert (declaree.status, absente.status) == ("declared", "not_declared")


def test_m2__les_decisions_publient_leur_statut(tmp_path: Path) -> None:
    """m2 : l'analyse des décisions écrit ``status`` sur **chaque** ligne de
    pipeline : ``declared`` pour un correcteur dont les classes sont déclarées (le
    correcteur réel, client scripté), ``not_declared`` pour une archive sans
    ``line_class`` (N3). Avant, la ligne déclarée portait ``null``."""
    (tmp_path / "declare").mkdir()
    (tmp_path / "archive").mkdir()
    declarees = _decisions(_json(run_decisions(tmp_path / "declare")))
    absentes = _decisions(_json(run_archive_sans_classes(tmp_path / "archive")))
    assert [ligne["status"] for ligne in declarees] == ["declared"], declarees
    assert [ligne["status"] for ligne in absentes] == ["not_declared"], absentes


def test_m2__un_v7_sans_status_est_refuse_au_chargement(tmp_path: Path) -> None:
    """m2 (« un v7 produit avant la fusion n'est pas un artefact de référence » ;
    zéro shim : un champ facultatif « pour relire un ancien v7 » en serait un) : le
    JSON d'un run de correction, relu sans le ``status`` de ses lignes de décisions
    (la forme de ``shim_ancien_v7.py``, v7 d'avant N3), est **refusé** par
    ``load_run_result`` (``RunResultError``), alors que le même JSON, ``status``
    présent, se charge. ``shim_ancien_v7`` : ce JSON était relu, et le rapport
    chiffrait ses comptes."""
    data = _json(run_decisions(tmp_path))
    assert _decisions(data), "contrôle du banc : le run porte des décisions"
    avec = tmp_path / "avec_status.json"
    avec.write_text(json.dumps(data), encoding="utf-8")
    assert load_run_result(avec).schema_version == 8, "contrôle : le v8 courant"
    for ligne in _decisions(data):
        ligne.pop("status")
    sans = tmp_path / "sans_status.json"
    sans.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(RunResultError):
        load_run_result(sans)


# --------------------------------------------------------------------------
# (f) m1 : plus de « cas complets » dans les textes livrés.
# --------------------------------------------------------------------------

#: Les textes livrés qui parlent au lecteur ou au mainteneur : le code (docstrings,
#: commentaires, chaînes) et les ressources servies. Les journaux de migration
#: (``*.md``) sont l'histoire de ce que chaque tranche a fait : ils ne sont pas
#: réécrits.
_TEXTES_LIVRES = {".py", ".js", ".json", ".html", ".css", ".yaml", ".yml", ".txt"}
_CAS_COMPLETS = re.compile(r"cas\s+complets?|complete\s+cases?", re.IGNORECASE)


def test_m1__aucun_texte_livre_ne_dit_cas_complets() -> None:
    """m1 (« docstrings « cas complets » corrigées » ; N4 : le test compare des
    **observations**, complètes sous ``exclude``, opérationnelles sous
    ``empty_page``) : aucun fichier de code ou de ressource de ``cinoc/`` ne
    contient « cas complets » (ni « complete cases »). Le rapport rendu ne le disait
    déjà plus (``test_n4``) ; ``inference.py``, ``metrics/stats.py``, ``analysis.py``,
    ``result.py`` et ``_inference_text.py`` le disaient encore."""
    trouves = []
    for chemin in sorted((RACINE / "cinoc").rglob("*")):
        if chemin.suffix not in _TEXTES_LIVRES or "__pycache__" in chemin.parts:
            continue
        lignes = chemin.read_text(encoding="utf-8", errors="replace").splitlines()
        for numero, ligne in enumerate(lignes, 1):
            if _CAS_COMPLETS.search(ligne):
                trouves.append(f"{chemin.relative_to(RACINE)}:{numero}")
    assert not trouves, f"« cas complets » : {trouves}"


# --------------------------------------------------------------------------
# (f) m4 : le refus N1 lève RunSpecError.
# --------------------------------------------------------------------------


def test_m4__le_refus_d_une_etape_sans_sortie_leve_run_spec_error(
    tmp_path: Path,
) -> None:
    """m4 (« le refus N1 lève ``RunSpecError`` ») : ``load_run_spec`` refuse une étape
    sans ``output_types`` par une ``RunSpecError`` — l'erreur du chargement d'une spec,
    que la CLI et le dépôt web savent déjà présenter —, qui est une ``CinocError`` et
    nomme l'étape. Le refus levait une ``CinocError`` nue, sans le type de son
    origine."""
    assert issubclass(RunSpecError, CinocError), "contrôle : la hiérarchie"
    chemin = _config(tmp_path, False)
    with pytest.raises(CinocError) as erreur:
        load_run_spec(chemin)
    assert isinstance(erreur.value, RunSpecError), (
        f"erreur levée : {type(erreur.value).__name__}, attendu RunSpecError"
    )
    assert ETAPE_MUETTE in str(erreur.value), (
        f"l'étape n'est pas nommée : {erreur.value}"
    )


# --------------------------------------------------------------------------
# (f) m5 : un schema_version qui n'est pas un entier.
# --------------------------------------------------------------------------

#: Ce que le message doit dire (« la version n'est pas un entier »).
_PAS_UN_ENTIER = re.compile(r"pas\s+un\s+entier|not\s+an?\s+integer", re.IGNORECASE)


@pytest.mark.parametrize("version", ["8", "v8"])
def test_m5__un_schema_version_qui_n_est_pas_un_entier_est_refuse_en_le_disant(
    tmp_path: Path, version: str
) -> None:
    """m5 (« un ``schema_version`` qui n'est pas un entier est refusé avec un message
    qui le dit ») : un JSON dont ``schema_version`` est la **chaîne** ``"8"`` (ou
    ``"v8"``) est refusé par ``load_run_result`` avec un message qui dit que la
    version n'est pas un entier — et qui ne prétend pas, comme avant, un « schéma
    v8, attendu v8 », qui envoie le lecteur chercher une différence qu'il ne voit
    pas. Contrôle : l'entier 8 se charge."""
    data = _json_de_run(tmp_path)
    ok = tmp_path / "entier.json"
    ok.write_text(json.dumps(data), encoding="utf-8")
    assert load_run_result(ok).schema_version == 8, "contrôle"
    chaine = tmp_path / "chaine.json"
    chaine.write_text(json.dumps({**data, "schema_version": version}), encoding="utf-8")
    with pytest.raises(RunResultError) as erreur:
        load_run_result(chaine)
    message = str(erreur.value)
    assert _PAS_UN_ENTIER.search(message), (
        f"le message ne dit pas que la version n'est pas un entier : {message[:300]}"
    )


# --------------------------------------------------------------------------
# (f) Les booléens significant de la tendance et de la rupture sont retirés.
# --------------------------------------------------------------------------


@pytest.mark.parametrize("resultat", [TrendResult, PettittResult])
def test_f__les_resultats_longitudinaux_n_ont_plus_de_champ_significant(
    resultat: type,
) -> None:
    """(f) (« les booléens ``significant`` de ``TrendResult`` et ``PettittResult``,
    sans consommateur et verdicts implicites, sont retirés » ; D11 et la règle
    « publier la p comme un nombre, étiquetée exploratoire ») : ni l'un ni l'autre
    ne porte plus de champ ``significant`` ; la p et ``alpha`` restent, d'où chacun
    lit ce qu'il veut. Le booléen était calculé (p ≤ α) sans que rien ne le lise."""
    champs = {champ.name for champ in dataclasses.fields(resultat)}
    assert "significant" not in champs, f"{resultat.__name__} : {sorted(champs)}"
    assert {"p_value", "alpha"} <= champs, "contrôle : la p et son seuil restent"
