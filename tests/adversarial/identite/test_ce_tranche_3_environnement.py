"""Tranche 3 · ``StepEnvironment`` : l'instantané du processus (§ 2.3 c, R9, R10).

``CONTRATS.md`` § 2.3 c : l'environnement est l'instantané du **processus** à la
fin de l'étape — ``sha256`` de chaque fichier de module hors stdlib présent dans
``sys.modules`` (``.py``, ``.so``, ``.pyd``), de chaque bibliothèque partagée
mappée (``/proc/self/maps`` sous Linux ; « partiel », écrit, ailleurs), de chaque
binaire lancé et des bibliothèques qu'il charge ; plateforme, implémentation et
version de l'interpréteur. C'est une **sur-approximation** : il contient aussi ce
que d'autres étapes ont chargé.

L'oracle est **le processus lui-même** : la brique de test lit ``sys.modules`` et
``/proc/self/maps`` à la fin de son ``execute`` et note les empreintes avec
``hashlib`` (``journal``) ; l'environnement enregistré doit les contenir toutes.
Le contrat nomme le champ (``StepRecord.environment``), pas sa forme : on y cherche
les empreintes, en valeur ou en clé.

Origine : ``k4_fichiers_executes_sys_modules.py``, ``k4_binaire_bibliotheque_
partagee.py`` (porté : le script ne lisait que ``ldd``), ``r2_p11`` pour le
caractère « sur-approximation » ; le reste est nouveau.

Non testé, et remonté : « mémoïsée par run » et « indépendant de l'ordre des
documents » (voir le rapport : l'instantané pris à la fin de chaque étape ne peut
être indépendant de l'ordre si un document charge un module que l'autre ne charge
pas ; le contrat ne dit pas à quel moment l'instantané est pris).
"""

from __future__ import annotations

import os
import platform
import subprocess
import sys
from pathlib import Path

import pytest

from tests.adversarial.identite._identite import (
    Scenario,
    canon,
    contient_empreinte,
    ecrire_module_partage,
    ecrire_paquet,
    faux_binaire_elf,
    sha_fichier,
)

pytestmark = pytest.mark.tranche("3")

LINUX = sys.platform == "linux"
IMPORTE_COMMUN = {"ce_tierce": {"importer": ["ce_commun"]}}


def _manquants(environnement: object, empreintes: dict[str, str]) -> list[str]:
    return sorted(
        Path(chemin).name
        for chemin, empreinte in empreintes.items()
        if not contient_empreinte(environnement, empreinte)
    )


def test_environnement__chaque_fichier_de_module_hors_stdlib_charge(
    tmp_path: Path,
) -> None:
    """§ 2.3 c : le ``sha256`` de **chaque** fichier de module hors stdlib présent
    dans ``sys.modules`` — ceux de Cinoc, de ses dépendances (extensions ``.so``
    comprises), de la brique, et un module qu'elle a chargé **dynamiquement**
    (``importlib.import_module``), hors de toute fermeture statique. La stdlib n'y
    est pas hachée (O4 : l'interpréteur la représente)."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    commun = ecrire_module_partage(scenario.paquets)
    execution = scenario.lancer(comportement=IMPORTE_COMMUN)
    environnement = execution.environnement("a")
    charges = {
        chemin: empreinte
        for ligne in execution.journal
        for chemin, empreinte in ligne["charges"].items()
    }
    assert str(commun) in charges, "le module chargé dynamiquement manque à l'oracle"
    assert any(chemin.endswith((".so", ".pyd")) for chemin in charges), (
        "aucune extension compilée dans l'oracle : le test ne regarde pas les .so"
    )
    absents = _manquants(environnement, charges)
    assert not absents, (
        f"{len(absents)} fichier(s) chargé(s) absent(s) de l'environnement, "
        f"dont {absents[:6]}"
    )
    stdlib = Path(os.__file__)
    assert not contient_empreinte(environnement, sha_fichier(stdlib)), (
        "la stdlib est hachée dans l'environnement : elle doit rester représentée "
        "par la version de l'interpréteur (O4)"
    )


def test_environnement__bibliotheques_partagees_mappees(tmp_path: Path) -> None:
    """§ 2.3 c : le ``sha256`` de chaque bibliothèque partagée mappée dans le
    processus (``/proc/self/maps``). Hors Linux, l'instantané dit **« partiel »**
    — la limite est écrite, pas tue."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    execution = scenario.lancer()
    environnement = execution.environnement("a")
    if not LINUX:
        assert "partiel" in canon(environnement).lower(), (
            "hors Linux, l'environnement n'écrit pas qu'il est partiel"
        )
        return
    mappees = execution.journal[-1]["mappees"]
    assert mappees, "l'oracle n'a vu aucune bibliothèque mappée"
    absents = _manquants(environnement, mappees)
    assert not absents, (
        f"{len(absents)} bibliothèque(s) mappée(s) absente(s) de l'environnement, "
        f"dont {absents[:6]}"
    )


@pytest.mark.skipif(not LINUX, reason="ld.so --list : Linux (otool -L ailleurs)")
def test_environnement__binaire_lance_et_bibliotheques_qu_il_charge(
    tmp_path: Path,
) -> None:
    """§ 2.3 c (R10) : pour chaque binaire lancé, le ``sha256`` de l'exécutable
    **et** des bibliothèques qu'il charge — dont celle qui lui est propre
    (``libce.so``, hors du binaire) et celles du système (``ldd``, oracle
    indépendant de ``ld.so --list``). ``k4_binaire_bibliotheque_partagee`` : le
    moteur de ``tesseract`` est dans ``libtesseract.so``, pas dans l'exécutable."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    dossier = tmp_path / "bin"
    executable, bibliotheque = faux_binaire_elf(dossier)
    execution = scenario.lancer(
        binaires=["ce_elf"],
        path_dirs=[dossier],
        comportement={"ce_tierce": {"lancer": ["ce_elf"]}},
    )
    environnement = execution.environnement("a")
    attendues = {"exécutable": executable, "libce.so": bibliotheque}
    for ligne in subprocess.run(
        ["ldd", str(executable)], capture_output=True, text=True, check=True
    ).stdout.splitlines():
        if "=>" in ligne and "(" in ligne:
            chemin = Path(ligne.split("=>")[1].split()[0])
            if chemin.is_file():
                attendues[chemin.name] = chemin
    absents = [
        nom
        for nom, chemin in attendues.items()
        if not contient_empreinte(environnement, sha_fichier(chemin.resolve()))
    ]
    assert not absents, (
        f"l'environnement ne porte pas l'empreinte de : {absents} "
        f"(binaire lancé : {executable.name})"
    )


def test_environnement__plateforme_implementation_et_interpreteur(
    tmp_path: Path,
) -> None:
    """§ 2.3 c : « plateforme, implémentation et version de l'interpréteur ». Le
    contrat ne fixe pas la forme : l'environnement doit **contenir** la version
    complète de l'interpréteur, le nom de l'implémentation et celui du système."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    environnement = canon(scenario.lancer().environnement("a")).lower()
    for attendu in (platform.python_version(), sys.implementation.name.lower()):
        assert attendu in environnement, (
            f"{attendu!r} (interpréteur ou implémentation) ne figure pas dans "
            "l'environnement enregistré"
        )
    systeme = {platform.system().lower(), sys.platform.lower()}
    assert any(nom in environnement for nom in systeme), (
        f"aucun de {sorted(systeme)} (le système) ne figure dans l'environnement"
    )


def test_environnement__sur_approximation_ce_que_d_autres_etapes_ont_charge(
    tmp_path: Path,
) -> None:
    """§ 2.3 c, I1 : l'instantané « contient aussi ce que d'autres étapes ont
    chargé ». L'étape ``a`` charge ``ce_commun`` ; l'étape ``b`` ne le touche pas ;
    l'environnement de ``b`` le contient — modifier ce fichier doit interdire la
    réutilisation de ``b`` autant que de ``a``."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    commun = ecrire_module_partage(scenario.paquets)
    execution = scenario.lancer(
        briques=[
            {"nom": "ce_a", "module": "ce_pkg", "kwargs": {"nom": "ce_a"}},
            {
                "nom": "ce_b",
                "module": "ce_pkg",
                "kwargs": {
                    "nom": "ce_b",
                    "entree": "raw_text",
                    "sortie": "corrected_text",
                },
            },
        ],
        etapes=[
            {"id": "a", "adapter": "ce_a"},
            {
                "id": "b",
                "adapter": "ce_b",
                "entrees": ["raw_text"],
                "sorties": ["corrected_text"],
            },
        ],
        comportement={"ce_a": {"importer": ["ce_commun"]}},
    )
    empreinte = sha_fichier(commun)
    assert contient_empreinte(execution.environnement("a"), empreinte)
    assert contient_empreinte(execution.environnement("b"), empreinte), (
        "l'environnement de `b` ne contient pas ce que `a` a chargé : ce n'est "
        "pas une sur-approximation du processus"
    )
