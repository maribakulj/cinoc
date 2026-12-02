"""Tranche 2 · ce que la tranche supprime (CONTRATS.md § 2.2, tableau « Supprime »).

Des gardes de forme, ciblées : inspection par import ou par arbre syntaxique, et
un message qui nomme **où** le symbole survit. Ils sont rouges tant que
``billed``, ``DocumentExecution.failed``, ``pools``, ``_two_stage_pipelines``,
``unit_key`` et ``served_models`` stocké existent ; « échec ⇒ aucun artefact »
est couvert par ``test_f2_etape_en_echec__lamont_est_conserve`` (forme), et
``repetition_dir`` seul garde-fou par ``test_f4_*`` (reprise).

Ce n'est pas une chasse aux mots : chaque test cible l'endroit que le contrat
désigne (champ, fonction, variable), et un symbole qui change simplement de nom
ne le fait pas passer.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

import cinoc
from cinoc.domain.provenance import ProvenanceRecord
from cinoc.domain.run import RunManifest
from cinoc.evaluation.result import DocumentUsage
from cinoc.pipeline.types import DocumentExecution

pytestmark = pytest.mark.tranche("2")

RACINE = Path(next(iter(cinoc.__path__))).resolve()


def _sources(sous_dossier: str = "") -> Iterator[tuple[Path, ast.Module]]:
    for chemin in sorted((RACINE / sous_dossier).rglob("*.py")):
        yield chemin, ast.parse(chemin.read_text("utf-8"), filename=str(chemin))


def _ou(chemin: Path, noeud: ast.AST) -> str:
    return f"{chemin.relative_to(RACINE.parent)}:{getattr(noeud, 'lineno', '?')}"


def _noms(arbre: ast.Module, nom: str) -> Iterator[ast.AST]:
    """Toute occurrence de ``nom`` : définition, variable, paramètre, mot-clé,
    attribut ou import."""
    for noeud in ast.walk(arbre):
        if (
            (isinstance(noeud, ast.Name) and noeud.id == nom)
            or (isinstance(noeud, ast.Attribute) and noeud.attr == nom)
            or (isinstance(noeud, ast.arg) and noeud.arg == nom)
            or (isinstance(noeud, ast.keyword) and noeud.arg == nom)
            or (
                isinstance(noeud, (ast.FunctionDef, ast.ClassDef)) and noeud.name == nom
            )
            or (isinstance(noeud, ast.alias) and noeud.name.split(".")[-1] == nom)
        ):
            yield noeud


def _survivants(nom: str, sous_dossier: str = "") -> list[str]:
    return [
        _ou(chemin, noeud)
        for chemin, arbre in _sources(sous_dossier)
        for noeud in _noms(arbre, nom)
    ]


def _champs(modele: type) -> set[str]:
    return set(getattr(modele, "__dataclass_fields__", {})) | set(
        getattr(modele, "model_fields", {})
    )


def test_supprime__billed_n_est_plus_un_champ_de_l_unite() -> None:
    """§ 2.2 « Supprime » : ``DocumentExecution.billed`` — la facture d'une
    unité en échec est l'``usage`` du record de l'étape fautive."""
    assert "billed" not in _champs(DocumentExecution), (
        "DocumentExecution porte encore `billed` (champ) : la facture de "
        "l'étape fautive doit être dans son StepRecord"
    )


def test_supprime__document_execution_failed_n_existe_plus() -> None:
    """§ 2.2 « Supprime » : ``DocumentExecution.failed`` (fabrique d'une unité
    « sans sortie ») — un échec est un record ``failed``, pas une exécution
    vide."""
    assert not hasattr(DocumentExecution, "failed"), (
        "DocumentExecution.failed existe encore : une unité en échec garde les "
        "records de son amont (F2)"
    )
    appels = [
        _ou(chemin, noeud)
        for chemin, arbre in _sources()
        for noeud in ast.walk(arbre)
        if isinstance(noeud, ast.Call)
        and isinstance(noeud.func, ast.Attribute)
        and noeud.func.attr == "failed"
        and isinstance(noeud.func.value, ast.Name)
        and noeud.func.value.id == "DocumentExecution"
    ]
    assert not appels, f"DocumentExecution.failed(…) appelé : {appels}"


def test_supprime__l_orchestrateur_ne_reconstruit_plus_l_echec() -> None:
    """§ 2.2 « Supprime » : « reconstruction de l'échec dans l'orchestrateur ».
    L'exécuteur **rend** l'échec dans les records ; l'orchestrateur n'attrape
    plus ``UNIT_FAILURES`` et n'en calcule plus le motif (``failure_reason``)."""
    orchestrateur = RACINE / "app" / "orchestrator.py"
    arbre = ast.parse(orchestrateur.read_text("utf-8"))
    restes = [
        f"{nom} ({_ou(orchestrateur, noeud)})"
        for nom in ("UNIT_FAILURES", "failure_reason")
        for noeud in _noms(arbre, nom)
    ]
    assert not restes, f"l'orchestrateur reconstruit encore l'échec : {restes}"


def test_supprime__pools_n_existe_plus_dans_l_evaluation() -> None:
    """§ 2.2 « Supprime » : ``pools`` — les analyses ``correction``,
    ``decisions`` et ``economics`` lisent l'étape cible et son entrée déclarée
    (A11), jamais le pool final du pipeline."""
    restes = _survivants("pools", "evaluation")
    assert not restes, f"`pools` survit dans l'évaluation : {restes}"


def test_supprime__two_stage_pipelines_n_existe_plus() -> None:
    """§ 2.2 « Supprime » : ``_two_stage_pipelines`` (deviner qu'un pipeline a
    deux étages d'après les types du pool) — la cible de la vue le dit."""
    restes = _survivants("_two_stage_pipelines")
    assert not restes, f"`_two_stage_pipelines` survit : {restes}"


def test_supprime__unit_key_n_existe_plus() -> None:
    """§ 2.2 « Supprime » : ``unit_key`` — la clé de reprise est par **étape**
    (``lookup_key``), jamais par unité."""
    restes = _survivants("unit_key")
    assert not restes, f"`unit_key` survit : {restes}"


def test_supprime__served_models_n_est_plus_stocke_a_l_unite_ni_au_run() -> None:
    """§ 2.2 « Supprime » et I7 : ``served_models`` stocké. Le modèle servi est
    publié par étape et par unité (le record), jamais en union au niveau du
    manifeste du run, sur la ligne d'usage de l'unité ni sur chaque artefact
    (précisions de la tranche 2 : la provenance d'un artefact renvoie au record)."""
    modeles = {
        "RunManifest": RunManifest,
        "DocumentUsage": DocumentUsage,
        "ProvenanceRecord": ProvenanceRecord,
    }
    stockes = sorted(
        nom for nom, modele in modeles.items() if "served_models" in _champs(modele)
    )
    assert not stockes, (
        f"`served_models` est encore un champ stocké de {stockes} : une union "
        "par run attribue à l'unité le modèle d'une autre"
    )
