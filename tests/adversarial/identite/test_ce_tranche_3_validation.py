"""Tranche 3 · la validation d'un record trouvé (F3, I1, N4, P10).

``CONTRATS.md`` § 2.2 et I1 : la recherche ne porte que sur le **déclaré** ; le
record trouvé n'est réutilisé que si la partie **calculée** de sa définition et
son **environnement**, recalculés dans le processus courant **en résolvant chaque
élément par son nom** (chercheurs de ``sys.meta_path`` sans importer le parent,
``shutil.which``), égalent ce qui est enregistré. Un échec de validation fait
**réexécuter l'étape et remplacer le record, dans le cache seulement**. Les
binaires, provisoirement dans la clé, sortent de la clé vers la validation.

Chaque scénario : un run ``fresh`` dans un processus, une modification **sur
disque** (une source, un module, un binaire, des poids), un run ``resume`` dans un
autre processus. Ce qui doit se produire est lu trois fois, indépendamment :

1. les appels de la brique (son journal) : l'étape a-t-elle été **réexécutée** ?
2. le cache, relu du disque : un **seul** record par étape et par document (le
   record périmé est remplacé, pas doublé sous une autre clé) ;
3. sa ``lookup_key`` : **inchangée** (ce qui a changé n'est pas dans la clé).

Origine : ``r2_p10_recherche_validation.py`` (cas a : poids ; cas b : module
résolu dans un autre venv), ``n5_resolution_sans_import.py``, ``k4_fichiers_
executes_sys_modules.py``, ``k4_binaire_bibliotheque_partagee.py`` (ces quatre
scripts ne rejouaient que la formule : ces tests exécutent des runs).
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

from tests.adversarial.identite._identite import (
    Execution,
    Scenario,
    ecrire_module_partage,
    ecrire_paquet,
    ecrire_paquet_dormant,
    faux_binaire,
    faux_binaire_elf,
    faux_tesseract,
    modifier,
)

pytestmark = pytest.mark.tranche("3")

PAS_POSIX = pytest.mark.skipif(os.name != "posix", reason="binaire factice : script sh")
LINUX = pytest.mark.skipif(sys.platform != "linux", reason="ld.so --list : Linux")
DOCUMENTS = ("d1", "d2")


def _refus_et_remplacement(
    premier: Execution,
    seconde: Execution,
    *,
    reexecutees: int,
    etapes: tuple[str, ...] = ("a",),
) -> None:
    """Le record périmé n'est pas réutilisé (``reexecutees`` appels de brique à la
    reprise), est **remplacé** (un seul record par étape et par document) et garde
    sa clé (rien de ce qui a changé n'est dans la partie déclarée)."""
    assert seconde.appels() == reexecutees, (
        f"{seconde.appels()} appel(s) de brique à la reprise, {reexecutees} "
        "attendu(s) : "
        "le record périmé a été relu au lieu d'être refusé par la validation"
    )
    for etape in etapes:
        for document in DOCUMENTS:
            anciens = premier.records_de(etape, document)
            nouveaux = seconde.records_de(etape, document)
            assert len(nouveaux) == 1, (
                f"{len(nouveaux)} records pour {document}/{etape} après la "
                "reprise : le record refusé n'a pas été remplacé (il reste sous son "
                "ancienne clé, un "
                "autre est écrit sous une clé nouvelle)"
            )
            assert nouveaux[0]["lookup_key"] == anciens[0]["lookup_key"], (
                "la clé de recherche a changé : ce qui a changé était dans la partie "
                "déclarée de la définition, au lieu d'être validé"
            )


def test_validation__sources_modifiees_d_un_module_de_la_fermeture(
    tmp_path: Path,
) -> None:
    """I1, F3 : une source de la brique modifiée sur disque (un commentaire) entre
    deux runs interdit la réutilisation — sans qu'aucun réglage déclaré ait
    bougé (``k3``/C17 : « brique modifiée sans relever sa version »)."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    premier = scenario.lancer()
    assert premier.appels() == 2
    modifier(scenario.paquets / "ce_pkg" / "profond.py")
    _refus_et_remplacement(premier, scenario.lancer(mode="resume"), reexecutees=2)


def test_validation__reprise_sans_changement_relit_tout(tmp_path: Path) -> None:
    """F3 : la validation n'est pas un refus systématique. Rien n'a changé sur
    disque, dans un **autre** processus : le record est réutilisé, l'étape n'est
    pas réexécutée — et la validation n'a rien importé que le run n'importait déjà
    (``ce_dormant``, présent dans l'environnement enregistré, n'est pas exécuté)."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    ecrire_paquet_dormant(scenario.paquets, scenario.marqueur)
    premier = scenario.lancer(precharge=["ce_dormant.sub"])
    assert scenario.marqueur.read_text().count("init") == 1
    seconde = scenario.lancer(mode="resume")
    assert seconde.appels() == 0
    assert seconde.relues() == {(d, "a") for d in DOCUMENTS}
    assert premier.environnement("a") is not None  # la validation a de quoi comparer
    assert scenario.marqueur.read_text().count("init") == 1


def test_validation__resolution_par_nom_sans_importer_le_parent(tmp_path: Path) -> None:
    """N4, N5 : l'environnement enregistré cite ``ce_dormant.sub`` (chargé par le
    run précédent). Le processus de la reprise ne l'a jamais importé ; la validation
    le **résout par son nom** (``finder.find_spec(nom, chemins du parent)``, composant
    par composant) et le re-hache — sans exécuter l'``__init__`` de ``ce_dormant``
    (``importlib.util.find_spec`` l'aurait exécuté). Une source de ``ce_dormant.sub``
    modifiée est détectée, et l'``__init__`` n'a toujours été exécuté qu'une fois."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    ecrire_paquet_dormant(scenario.paquets, scenario.marqueur)
    premier = scenario.lancer(precharge=["ce_dormant.sub"])
    modifier(scenario.paquets / "ce_dormant" / "sub.py")
    seconde = scenario.lancer(mode="resume")
    assert scenario.marqueur.read_text().count("init") == 1, (
        "la validation a exécuté l'__init__ d'un paquet qu'elle ne faisait que résoudre"
    )
    _refus_et_remplacement(premier, seconde, reexecutees=2)


@pytest.mark.parametrize(
    "variante",
    [
        pytest.param("brique", id="la-brique-elle-meme"),
        pytest.param("module_dynamique", id="un-module-charge-dynamiquement"),
    ],
)
def test_validation__module_resolu_dans_un_autre_venv(
    tmp_path: Path, variante: str
) -> None:
    """r2_p10 (b), I1 : le run 1 résout ``ce_pkg`` (ou ``ce_commun``) dans ``venv1`` ;
    le run 2 le résout dans ``venv2`` (autre contenu). Le fichier **enregistré**
    reste intact sur disque : comparer le chemin enregistré laisserait passer. La
    validation résout par **nom**, trouve le module d'aujourd'hui et le refuse."""
    scenario = Scenario(tmp_path)
    venv1, venv2 = tmp_path / "venv1", tmp_path / "venv2"
    for venv, valeur in ((venv1, "v1"), (venv2, "v2")):
        venv.mkdir()
        ecrire_paquet(venv, valeur=valeur if variante == "brique" else "v1")
        ecrire_module_partage(venv, valeur=valeur if variante != "brique" else "v1")
    comportement = (
        {"ce_tierce": {"importer": ["ce_commun"]}} if variante != "brique" else {}
    )
    premier = scenario.lancer(chemins=[venv1], comportement=comportement)
    assert (venv1 / "ce_pkg" / "profond.py").is_file()
    seconde = scenario.lancer(mode="resume", chemins=[venv2], comportement=comportement)
    _refus_et_remplacement(premier, seconde, reexecutees=2)


def test_validation__module_charge_dynamiquement_refuse_aussi_l_etape_aval(
    tmp_path: Path,
) -> None:
    """I1 (« même importé par une autre étape, ou paresseusement ») : ``a`` charge
    ``ce_commun`` par ``importlib`` (hors de toute fermeture statique) ; ``b`` ne le
    touche pas. Modifier ``ce_commun.py`` interdit la réutilisation de **toutes les
    deux** : l'environnement est une sur-approximation, et la sortie de ``a`` n'a
    pas changé, donc la clé de ``b`` non plus."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    commun = ecrire_module_partage(scenario.paquets)
    options = {
        "briques": [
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
        "etapes": [
            {"id": "a", "adapter": "ce_a"},
            {
                "id": "b",
                "adapter": "ce_b",
                "entrees": ["raw_text"],
                "sorties": ["corrected_text"],
            },
        ],
        "comportement": {"ce_a": {"importer": ["ce_commun"]}},
    }
    premier = scenario.lancer(**options)  # type: ignore[arg-type]
    modifier(commun)
    seconde = scenario.lancer(mode="resume", **options)  # type: ignore[arg-type]
    _refus_et_remplacement(premier, seconde, reexecutees=4, etapes=("a", "b"))


@PAS_POSIX
def test_validation__poids_remplaces(tmp_path: Path) -> None:
    """r2_p10 (a), I1, P15 : ``fra.traineddata`` remplacé entre deux runs, l'adaptateur
    ``tesseract`` du socle sous un faux binaire : le record n'est pas relu, il est
    **remplacé** sous la même clé. (Le sha256 des poids est aujourd'hui dans la clé
    par ``system_binaries`` : le moteur est bien réexécuté, mais sous une **autre**
    clé, et l'ancien record reste — c'est ce que le contrat sépare.)"""
    scenario = Scenario(tmp_path)
    tessdata = tmp_path / "tessdata"
    tessdata.mkdir()
    poids = tessdata / "fra.traineddata"
    poids.write_bytes(b"poids v1")
    dossier, journal = tmp_path / "bin", tmp_path / "ocr.log"
    faux_tesseract(dossier, tessdata, journal)
    options = {
        "briques": [],
        "etapes": [{"id": "a", "adapter": "tesseract:ocr"}],
        "adapter_kwargs": {"tesseract:ocr": {"label": "ocr", "lang": "fra"}},
        "path_dirs": [dossier],
    }
    premier = scenario.lancer(**options)  # type: ignore[arg-type]
    assert journal.read_text().count("ocr") == 2
    poids.write_bytes(b"poids v2 : autre modele")
    seconde = scenario.lancer(mode="resume", **options)  # type: ignore[arg-type]
    assert journal.read_text().count("ocr") == 4, (
        "les poids remplacés n'ont pas refusé le record"
    )
    for document in DOCUMENTS:
        nouveaux = seconde.records_de("a", document)
        assert len(nouveaux) == 1, (
            f"{len(nouveaux)} records pour {document} : le record aux anciens poids "
            "n'est pas remplacé (la clé change avec les poids)"
        )
        assert (
            nouveaux[0]["lookup_key"]
            == premier.records_de("a", document)[0]["lookup_key"]
        )


@PAS_POSIX
def test_validation__binaire_dont_la_sortie_de_version_change(tmp_path: Path) -> None:
    """§ 2.2 (validation), précisions de la tranche 2 : « toute sortie ``--version``
    doit être identique ». ``ce_exe`` passe de 1.0 à 2.0 entre deux runs : l'étape est
    réexécutée, le record remplacé — et la clé, elle, ne contient plus les binaires."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    dossier = tmp_path / "bin"
    faux_binaire(dossier, "ce_exe", "1.0")
    options = {"binaires": ["ce_exe"], "path_dirs": [dossier]}
    premier = scenario.lancer(**options)  # type: ignore[arg-type]
    faux_binaire(dossier, "ce_exe", "2.0")
    seconde = scenario.lancer(mode="resume", **options)  # type: ignore[arg-type]
    _refus_et_remplacement(premier, seconde, reexecutees=2)


@PAS_POSIX
def test_validation__binaire_aux_octets_changes_meme_version(tmp_path: Path) -> None:
    """I1 : l'exécutable lui-même modifié (mêmes octets de ``--version``). Seule
    l'empreinte de l'exécutable résolu le révèle."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    dossier = tmp_path / "bin"
    executable = faux_binaire(dossier, "ce_exe", "1.0")
    options = {"binaires": ["ce_exe"], "path_dirs": [dossier]}
    premier = scenario.lancer(**options)  # type: ignore[arg-type]
    modifier(executable, "# autre construction, même version\n")
    seconde = scenario.lancer(mode="resume", **options)  # type: ignore[arg-type]
    _refus_et_remplacement(premier, seconde, reexecutees=2)


@PAS_POSIX
def test_validation__binaire_resolu_ailleurs_par_le_nom(tmp_path: Path) -> None:
    """§ 2.2 : « binaire -> ``shutil.which(nom)`` ». Au run 1, ``ce_exe`` est dans
    ``bin1`` ; au run 2, ``bin2`` précède ``bin1`` dans le ``PATH`` et porte un autre
    ``ce_exe`` qui répond la **même** version. L'exécutable enregistré est intact :
    seule la résolution par nom voit que le binaire d'aujourd'hui est un autre."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    bin1, bin2 = tmp_path / "bin1", tmp_path / "bin2"
    faux_binaire(bin1, "ce_exe", "1.0")
    autre = faux_binaire(bin2, "ce_exe", "1.0")
    modifier(autre, "# un autre exécutable\n")
    premier = scenario.lancer(binaires=["ce_exe"], path_dirs=[bin1])
    seconde = scenario.lancer(
        mode="resume", binaires=["ce_exe"], path_dirs=[bin2, bin1]
    )
    assert shutil.which("ce_exe", path=str(bin1)) != shutil.which(
        "ce_exe", path=str(bin2)
    )
    _refus_et_remplacement(premier, seconde, reexecutees=2)


@LINUX
def test_validation__bibliotheque_d_un_binaire_modifiee(tmp_path: Path) -> None:
    """I1 (``k4_binaire_bibliotheque_partagee``) : l'exécutable est intact, sa
    bibliothèque propre (``libce.so``, trouvée par ``ld.so --list``) change. Le moteur
    de ``tesseract`` est dans ``libtesseract.so`` : l'empreinte de l'exécutable seule
    ne dit rien de lui."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    dossier = tmp_path / "bin"
    _, bibliotheque = faux_binaire_elf(dossier)
    options = {
        "binaires": ["ce_elf"],
        "path_dirs": [dossier],
        "comportement": {"ce_tierce": {"lancer": ["ce_elf"]}},
    }
    premier = scenario.lancer(**options)  # type: ignore[arg-type]
    bibliotheque.write_bytes(bibliotheque.read_bytes() + b"\x00" * 16)
    seconde = scenario.lancer(mode="resume", **options)  # type: ignore[arg-type]
    _refus_et_remplacement(premier, seconde, reexecutees=2)


@PAS_POSIX
def test_validation__les_binaires_ne_sont_plus_dans_la_cle(tmp_path: Path) -> None:
    """§ 2.2 et précisions de la tranche 2 : « la tranche 3 les range dans la
    validation ». Deux caches, deux versions de ``ce_exe`` : la ``lookup_key`` de
    chaque étape est **la même** ; les définitions, elles, diffèrent."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    dossier = tmp_path / "bin"
    faux_binaire(dossier, "ce_exe", "1.0")
    un = scenario.lancer(
        cache=tmp_path / "c1", binaires=["ce_exe"], path_dirs=[dossier]
    )
    faux_binaire(dossier, "ce_exe", "2.0")
    deux = scenario.lancer(
        cache=tmp_path / "c2", binaires=["ce_exe"], path_dirs=[dossier]
    )
    for document in DOCUMENTS:
        (a,) = un.records_de("a", document)
        (b,) = deux.records_de("a", document)
        assert a["lookup_key"] == b["lookup_key"], (
            "la version d'un binaire change la clé de recherche : il est encore "
            "dans la partie déclarée"
        )
        assert a["definition"] != b["definition"]
