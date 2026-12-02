"""Tranche 3 · ``StepDefinition`` : ce qui identifie une brique (§ 2.3 c, I1).

``CONTRATS.md`` § 2.3 c : la définition (portable) hache les **sources sur disque**
de la brique et de sa **fermeture d'imports statique** (graphe AST, résolu sans
import), les fichiers de poids, les distributions tierces et la sortie complète
de ``--version`` de chaque binaire. Elle est **indépendante de ce que le processus
a chargé** (N5) ; un paquet qui modifie son ``__path__`` à l'exécution est
étiqueté ``resolution_statique``.

Chaque scénario tourne dans des **processus neufs** (``_pilote.py``) sur un paquet
tiers écrit sur disque : c'est la seule façon d'observer « indépendante de
l'histoire du processus », et de modifier une source sans toucher au dépôt. La
définition est lue **du disque** (``StepRecord.definition`` du cache) : le contrat
nomme le champ, pas ses sous-champs, donc les tests comparent des définitions
entre elles (égales, différentes) et cherchent des empreintes calculées avec
``hashlib`` — jamais une clé précise.

Origine : ``r2_p11_definition_chargee.py`` (68 ou 69 modules pour le même CER),
``k4_fichiers_executes_sys_modules.py`` (porté et réécrit : le script ne rejouait
que la formule), ``r3_n4_n5_rejeu.py`` ; le reste est nouveau.
"""

from __future__ import annotations

import importlib.metadata
import os
from pathlib import Path

import pytest

from tests.adversarial.identite._identite import (
    Scenario,
    canon,
    contient_empreinte,
    copie_de_cinoc,
    ecrire_paquet,
    ecrire_paquet_chemin,
    faux_binaire,
    faux_tesseract,
    modifier,
    sha_fichier,
)

pytestmark = pytest.mark.tranche("3")

POSIX = os.name == "posix"


def _definition(scenario: Scenario, cache: str, **options: object) -> str:
    execution = scenario.lancer(cache=scenario.racine / cache, **options)  # type: ignore[arg-type]
    return canon(execution.definition("a"))


#: Les fichiers dont la modification — un simple commentaire — change la définition.
FERMETURE = [
    pytest.param("ce_pkg/brique.py", id="la-brique-elle-meme"),
    pytest.param("ce_pkg/aide.py", id="import-direct"),
    pytest.param("ce_pkg/profond.py", id="import-transitif"),
    pytest.param("ce_pkg/paresseux.py", id="import-dans-une-fonction"),
    pytest.param("ce_pkg/sous/x.py", id="sous-paquet"),
    pytest.param("ce_pkg/__init__.py", id="init-du-paquet"),
]


@pytest.mark.parametrize("fichier", FERMETURE)
def test_definition__un_py_de_la_fermeture_statique_la_change(
    tmp_path: Path, fichier: str
) -> None:
    """§ 2.3 c, I1 : « toute modification d'un ``.py`` de cette fermeture change
    la définition » — même un commentaire, même un module que le processus n'a
    **jamais chargé** (``paresseux``, importé dans une fonction que ce run
    n'appelle pas) : la fermeture est lue à l'AST, pas à ``sys.modules``."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    avant = _definition(scenario, "c1")
    modifier(scenario.paquets / fichier)
    apres = _definition(scenario, "c2")
    assert apres != avant, (
        f"la définition de l'étape est identique après modification de {fichier} : "
        "elle ne hache pas les sources sur disque de la fermeture statique"
    )


def test_definition__un_fichier_hors_de_la_fermeture_ne_la_change_pas(
    tmp_path: Path,
) -> None:
    """§ 2.3 c : la fermeture est **limitée** à ce que la brique atteint.
    ``ce_autre`` (jamais importé) change sans effet ; ``profond`` (atteint par
    deux imports) change la définition — la seule différence entre les deux est
    ce que l'AST des imports atteint."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    base = _definition(scenario, "c1")
    modifier(scenario.paquets / "ce_autre" / "z.py")
    assert _definition(scenario, "c2") == base, (
        "un fichier qu'aucun import n'atteint a changé la définition"
    )
    modifier(scenario.paquets / "ce_pkg" / "profond.py")
    assert _definition(scenario, "c3") != base, (
        "un fichier atteint par la fermeture statique ne change pas la définition"
    )


def test_definition__independante_de_ce_que_le_processus_a_charge(
    tmp_path: Path,
) -> None:
    """§ 2.3 c, I3, N5 : trois processus qui chargent des **ensembles de modules
    différents** (dont un module de la fermeture de la brique, chargé dans l'un
    et pas dans les autres) donnent la **même** définition ; et cette définition
    suit pourtant les sources (elle change quand un fichier de la fermeture
    change) — l'égalité n'est donc pas un vide."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    nu = _definition(scenario, "c1")
    charge_dans_la_brique = _definition(
        scenario,
        "c2",
        comportement={"ce_tierce": {"paresseux": True}},
        precharge=["cinoc.formats.images"],
    )
    charge_ailleurs = _definition(
        scenario,
        "c3",
        precharge=["scipy.stats", "cinoc.evaluation.longitudinal", "ce_pkg.sous.x"],
    )
    assert nu == charge_dans_la_brique == charge_ailleurs, (
        "la définition dépend de l'ensemble des modules chargés par le processus"
    )
    modifier(scenario.paquets / "ce_pkg" / "paresseux.py")
    assert _definition(scenario, "c4") != nu, (
        "égale entre processus, mais aveugle aux sources : elle ne hache rien"
    )


def test_definition__fermeture_de_cinoc_pour_une_brique_du_socle(
    tmp_path: Path,
) -> None:
    """§ 2.3 c : « pour une brique first-party : les paquets cinoc atteints ».
    Une copie des sources de ``cinoc``, placée avant l'installation, donne la même
    définition que l'original (elle ne dépend pas de l'emplacement) ; un ``.py``
    de la brique ``precomputed`` modifié la change ; un fichier de ``cinoc.reports``
    — couche que ``precomputed`` n'atteint pas — ne la change pas."""
    scenario = Scenario(tmp_path)
    for document in scenario.documents:
        (tmp_path / "corpus" / f"{document}.src.txt").write_text(
            "texte", encoding="utf-8"
        )
    options = {
        "briques": [],
        "etapes": [{"id": "a", "adapter": "precomputed:src"}],
        "adapter_kwargs": {"precomputed:src": {"source_label": "src"}},
    }
    original = _definition(scenario, "c0", **options)
    copie = copie_de_cinoc(tmp_path / "copie")
    identique = _definition(scenario, "c1", pythonpath=copie, **options)
    assert identique == original, (
        "les mêmes sources, ailleurs sur le disque, donnent une autre définition"
    )
    modifier(copie / "cinoc" / "reports" / "__init__.py")
    assert _definition(scenario, "c2", pythonpath=copie, **options) == original, (
        "une source de cinoc.reports, que `precomputed` n'atteint pas, a changé "
        "sa définition"
    )
    modifier(copie / "cinoc" / "adapters" / "ocr" / "precomputed.py")
    assert _definition(scenario, "c3", pythonpath=copie, **options) != original, (
        "une source de la brique `precomputed` a changé sans changer sa définition"
    )


def test_definition__un_paquet_qui_modifie_son_path_est_etiquete(
    tmp_path: Path,
) -> None:
    """§ 2.3 c : « un paquet qui modifie son ``__path__`` à l'exécution est
    étiqueté ``resolution_statique`` » — la résolution statique ne voit pas ce
    qu'il charge ; la définition le dit au lieu de le taire. Un paquet ordinaire
    n'est pas étiqueté."""
    scenario = Scenario(tmp_path)
    ecrire_paquet_chemin(scenario.paquets)
    ecrire_paquet(scenario.paquets)
    etiquete = _definition(
        scenario,
        "c1",
        briques=[
            {"nom": "ce_tierce", "module": "ce_chemin", "kwargs": {"nom": "ce_tierce"}}
        ],
    )
    assert "resolution_statique" in etiquete, (
        "la définition d'un paquet qui modifie son __path__ n'est pas étiquetée "
        f"`resolution_statique` : {etiquete[:300]}"
    )
    ordinaire = _definition(scenario, "c2")
    assert "resolution_statique" not in ordinaire


def test_definition__distributions_tierces_de_la_fermeture(tmp_path: Path) -> None:
    """§ 2.3 c : ``{distribution tierce chargée : version}``. La brique importe
    ``yaml`` ; la définition porte la version de PyYAML, lue ici par
    ``importlib.metadata`` — et pas celle d'une distribution que la brique
    n'atteint pas."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    definition = scenario.lancer().definition("a")
    version = importlib.metadata.version("pyyaml")
    assert contient_empreinte(definition, version), (
        f"PyYAML {version}, importé par la brique, n'est pas dans sa définition"
    )
    assert any("pyyaml" in f.lower() for f in _feuilles(definition))


def _feuilles(valeur: object) -> list[str]:
    from tests.adversarial.identite._identite import feuilles

    return list(feuilles(valeur))


@pytest.mark.skipif(not POSIX, reason="binaire factice : script sh")
def test_definition__sortie_complete_de_version_des_binaires(tmp_path: Path) -> None:
    """§ 2.3 c : ``{binaire : sortie complète de --version}`` — toutes les lignes,
    pas la première. Le binaire factice en écrit deux ; la définition garde la
    seconde (``build 4242``)."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    dossier = tmp_path / "bin"
    exe = faux_binaire(dossier, "ce_exe", "1.0")
    exe.write_text(
        '#!/bin/sh\nif [ "$1" = "--version" ]; then\n'
        '  echo "ce_exe 1.0"; echo "build 4242"\nfi\n'
    )
    execution = scenario.lancer(binaires=["ce_exe"], path_dirs=[dossier])
    assert contient_empreinte(execution.definition("a"), "build 4242"), (
        "la définition ne porte pas la sortie complète de `ce_exe --version`"
    )


@pytest.mark.skipif(not POSIX, reason="binaire factice : script sh")
def test_definition__poids_charges_dans_la_definition_pas_dans_la_cle(
    tmp_path: Path,
) -> None:
    """§ 2.3 c (P15) et § 2.2 : le ``sha256`` du fichier de poids que l'adaptateur
    ``tesseract`` lit (``<lang>.traineddata``) est dans la **définition** (partie
    calculée), pas dans la ``lookup_key`` (partie déclarée) : des poids remplacés
    changent la définition et laissent la clé — c'est la validation qui refusera
    la réutilisation (F3)."""
    scenario = Scenario(tmp_path)
    tessdata = tmp_path / "tessdata"
    tessdata.mkdir()
    poids = tessdata / "fra.traineddata"
    poids.write_bytes(b"poids v1")
    dossier = tmp_path / "bin"
    faux_tesseract(dossier, tessdata)
    options = {
        "briques": [],
        "etapes": [{"id": "a", "adapter": "tesseract:ocr"}],
        "adapter_kwargs": {"tesseract:ocr": {"label": "ocr", "lang": "fra"}},
        "path_dirs": [dossier],
    }
    premier = scenario.lancer(cache=tmp_path / "c1", **options)  # type: ignore[arg-type]
    (record1,) = premier.records_de("a", "d1")
    assert contient_empreinte(record1["definition"], sha_fichier(poids)), (
        "le sha256 des poids lus n'est pas dans la définition de l'étape"
    )
    poids.write_bytes(b"poids v2 : autre modele")
    second = scenario.lancer(cache=tmp_path / "c2", **options)  # type: ignore[arg-type]
    (record2,) = second.records_de("a", "d1")
    assert canon(record2["definition"]) != canon(record1["definition"])
    assert record2["lookup_key"] == record1["lookup_key"], (
        "la clé de recherche change avec les poids : ils sont encore dans la partie "
        "déclarée (clé), au lieu de la partie calculée (validation)"
    )
