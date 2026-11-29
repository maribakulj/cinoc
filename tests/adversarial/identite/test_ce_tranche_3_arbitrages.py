"""Tranche 3 · arbitrages du mainteneur du 29/11 (``CONTRATS.md`` § 2.3, « Arbitrages
du mainteneur du 29/11 sur la tranche 3 » et puce « Dépendance ``bagit`` (révisée) »).

Ce fichier **complète** les autres tests de la tranche ; il ne répète pas ce qu'ils
vérifient déjà (ancre fausse refusée, relecture octets identiques, séparation
« aucun total 107 », réévaluation sans moteur…).

=========================  =========================================================
Arbitrage                  Ce que le test affirme
=========================  =========================================================
Intégrité ≠ authenticité   ``verify`` sans ancre fournie conclut « intégrité
                           seulement » (CLI, et capacité ``app``) ; avec une ancre
                           indépendante égale : authenticité ; différente : refus ;
                           le fichier voisin ``<archive>.anchor``, réécrit avec
                           l'archive, n'authentifie jamais.
Coûts                      deux grandeurs publiées (historique des observations
                           réutilisées ; engagé pendant ce run), de valeurs exactes,
                           jamais additionnées.
Quatre opérations          relecture, reproduction métrologique (aucun moteur),
                           réévaluation (``derived_from``), réexécution (moteur
                           rappelé) : le guide et ``cinoc archive --help`` les nomment.
Stabilité d'installation   ``bagit`` vient de la distribution ``bagit`` ; aucune
                           distribution n'écrit le fichier d'une autre ; ``pip check``
                           propre ; aucun test n'importe dinglehopper/OCR-D en
                           processus ; l'environnement des oracles est défini.
Mémoïsation                un fichier de la fermeture d'une brique modifié pendant un
                           run est détecté, ou la limite est publiée.
=========================  =========================================================

**Oracles indépendants** : ``hashlib`` (empreinte racine, empreintes de fichiers),
``importlib.metadata`` et le ``RECORD`` des distributions (qui a écrit quel fichier),
``ast`` (imports des tests), ``pip check``.

**Ce que le contrat ne fixe pas** (donc non figé ici) : le nom de la grandeur
publiée par la capacité ``app`` pour dire « authentifiée » (le test cherche un attribut
public dont le nom contient ``authentic``, ``anchor`` ou ``ancre``) ; le nom des deux
grandeurs de coût (le test lit la structure du JSON) ; le mécanisme de détection d'une
modification pendant un run ; le nom de l'opération qui réexécute les moteurs (le test
cherche une méthode publique d'``Archive`` qui prend ``registry`` hors ``rescore`` et
``reproduce``). Les points qui m'ont semblé ambigus sont remontés au rapport.
"""

from __future__ import annotations

import ast
import contextlib
import importlib.metadata
import inspect
import io
import json
import re
import subprocess
import sys
import unicodedata
from collections import defaultdict
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.errors import CinocError
from cinoc.domain.evaluation import EvaluationSpec
from cinoc.domain.usage import ResourceUsage
from tests.adversarial._contrat import ContratNonImplemente
from tests.adversarial.applicabilite_echecs._kit import corpus, spec
from tests.adversarial.etape._etape import par_document
from tests.adversarial.identite._identite import (
    SORTIES_1,
    SORTIES_2,
    Brique,
    Scenario,
    avec_run_id,
    canon,
    classe_archive,
    contient_empreinte,
    echoue,
    ecrire_paquet,
    empreinte_racine,
    etape,
    lancer,
    monter_campagne,
    octets_de,
    ouvrir,
    pipeline,
    registre,
    resceller_comme_un_attaquant,
    sceller,
    sha_fichier,
    texte,
)

pytestmark = pytest.mark.tranche("3")

T = ArtifactType
RACINE_DEPOT = Path(__file__).resolve().parents[3]


# --------------------------------------------------------------------------
# Outils : CLI en processus, texte normalisé
# --------------------------------------------------------------------------


def _cli(*argv: str) -> tuple[int, str, str]:
    """``cinoc <argv>`` dans ce processus : ``(code, stdout, stderr)``."""
    from cinoc.interfaces.cli import main

    sortie, erreur = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(erreur):
        try:
            code = main(list(argv))
        except SystemExit as exc:  # --help, erreurs d'argparse
            code = exc.code if isinstance(exc.code, int) else 1
    return code, sortie.getvalue(), erreur.getvalue()


def _norme(texte_: str) -> str:
    """Minuscules, sans accents, espaces et tirets réduits : comparer des mots."""
    sans_accents = "".join(
        c
        for c in unicodedata.normalize("NFD", texte_.lower())
        if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"[\s\-‑–—]+", " ", sans_accents)


#: Une revendication d'authenticité : ce qu'un verdict « intégrité seulement » ne
#: peut jamais contenir.
_REVENDIQUE = re.compile(
    r"\bauthentique\b|\bauthentic\b"
    r"|authenticite (est )?(confirmee|verifiee|etablie|prouvee|garantie)"
    r"|authenticity (is )?(confirmed|verified|established|proven|guaranteed)"
)


def _sceller_campagne(tmp_path: Path) -> tuple[Any, Path, Any]:
    campagne = monter_campagne(tmp_path / "campagne")
    destination = tmp_path / "archive"
    archive = sceller(
        cache=campagne.cache,
        spec=campagne.spec,
        resultat=campagne.resultat,
        destination=destination,
    )
    return campagne, destination, archive


def _aide_de_verify_a_une_option_de_langue() -> bool:
    return "--lang" in _cli("archive", "verify", "--help")[1]


def _alterer_et_resceller(destination: Path) -> str:
    """L'attaque de l'ancre voisine : l'archive est modifiée, ses manifestes sont
    régénérés (valide pour tout lecteur BagIt) **et** ``<archive>.anchor`` est
    réécrit avec la nouvelle empreinte racine. Rend la nouvelle empreinte."""
    chemin = destination / "data" / "run_result.json"
    resultat = json.loads(chemin.read_text("utf-8"))
    resultat["manifest"]["metadata"]["intrus"] = "x"
    chemin.write_text(json.dumps(resultat), encoding="utf-8")
    nouvelle = resceller_comme_un_attaquant(destination)
    destination.with_name(f"{destination.name}.anchor").write_text(
        nouvelle + "\n", encoding="utf-8"
    )
    return nouvelle


# --------------------------------------------------------------------------
# Arbitrage « intégrité ≠ authenticité »
# --------------------------------------------------------------------------


def test_authenticite__cli_verify_sans_ancre_conclut_integrite_seulement(
    tmp_path: Path,
) -> None:
    """Arbitrage « Intégrité ≠ authenticité » : « `verify` sans ancre fournie par
    l'utilisateur conclut *intégrité seulement* ; … le rapport et la CLI le disent ».
    Une archive intacte, **avec** son fichier voisin ``<archive>.anchor`` juste à côté
    (que ``seal`` a écrit) : sans ``--anchor``, la CLI ne le lit pas pour s'authentifier
    et ne revendique jamais l'authenticité. En anglais aussi si la CLI a les deux
    langues (option ``--lang``)."""
    _, destination, _ = _sceller_campagne(tmp_path)
    assert destination.with_name("archive.anchor").is_file()
    code, sortie, erreur = _cli("archive", "verify", str(destination))
    assert code == 0, f"verify refuse une archive intacte : {erreur!r}"
    lu = _norme(sortie)
    assert "integrite seulement" in lu, (
        f"la conclusion « intégrité seulement » est absente de : {sortie!r}"
    )
    assert not _REVENDIQUE.search(lu), (
        f"verify sans ancre revendique l'authenticité : {sortie!r}"
    )
    if _aide_de_verify_a_une_option_de_langue():
        code, sortie, erreur = _cli(
            "archive", "verify", str(destination), "--lang", "en"
        )
        assert code == 0, erreur
        lu = _norme(sortie)
        assert "integrity only" in lu, f"« integrity only » absent de : {sortie!r}"
        assert not _REVENDIQUE.search(lu), sortie


def test_authenticite__cli_verify_avec_ancre_egale_confirme_l_authenticite(
    tmp_path: Path,
) -> None:
    """Arbitrage : « l'authenticité exige une ancre transmise par un canal
    indépendant, comparée seulement quand elle est fournie ». Ancre = ``sha256`` du
    ``tagmanifest`` (``hashlib``), passée en 64 hexadécimaux : la CLI conclut
    à l'authenticité, et ne dit plus « intégrité seulement »."""
    _, destination, _ = _sceller_campagne(tmp_path)
    ancre = empreinte_racine(destination)
    code, sortie, erreur = _cli(
        "archive", "verify", str(destination), "--anchor", ancre
    )
    assert code == 0, f"ancre égale refusée : {erreur!r}"
    lu = _norme(sortie)
    assert "authenticite" in lu, f"aucun verdict d'authenticité dans : {sortie!r}"
    assert "integrite seulement" not in lu, (
        f"ancre égale : verify conclut encore « intégrité seulement » : {sortie!r}"
    )
    assert not re.search(r"authenticite (n est pas|non|pas) ", lu), sortie


def test_authenticite__cli_verify_avec_ancre_differente_refuse(tmp_path: Path) -> None:
    """Arbitrage : une ancre fournie et **différente** est un refus, jamais un
    verdict : code de sortie non nul, aucune revendication d'authenticité sur la
    sortie standard, et l'erreur parle de l'ancre."""
    _, destination, _ = _sceller_campagne(tmp_path)
    fausse = "0" * 64
    code, sortie, erreur = _cli(
        "archive", "verify", str(destination), "--anchor", fausse
    )
    assert code != 0, "une ancre différente de l'empreinte racine est acceptée"
    assert not _REVENDIQUE.search(_norme(sortie)), sortie
    assert re.search(r"ancre|anchor", _norme(erreur + sortie)), (
        f"le refus ne nomme pas l'ancre : {erreur!r}"
    )


def test_authenticite__ancre_voisine_reecrite_avec_l_archive_n_authentifie_jamais(
    tmp_path: Path,
) -> None:
    """Arbitrage : « le fichier voisin ``<archive>.anchor`` est une commodité :
    altérable avec l'archive, il n'est **pas** un ancrage de confiance
    indépendant ». L'attaquant modifie l'archive, la re-scelle (``bagit`` la dit
    valide) et réécrit ``<archive>.anchor`` : tout est **cohérent**. Alors :

    1. ``verify`` sans ancre conclut « intégrité seulement », jamais l'authenticité ;
    2. ``verify --anchor <archive>.anchor`` (le fichier voisin passé comme ancre) ne
       compte pas non plus comme authentification : refus, ou « intégrité seulement » ;
    3. l'ancre **publiée avant** l'attaque (autre canal) refuse l'archive altérée."""
    _, destination, archive = _sceller_campagne(tmp_path)
    publiee = archive.root_fingerprint
    nouvelle = _alterer_et_resceller(destination)
    assert nouvelle != publiee
    voisine = destination.with_name("archive.anchor")
    assert voisine.read_text("utf-8").strip() == nouvelle, "mise en scène incohérente"

    code, sortie, erreur = _cli("archive", "verify", str(destination))
    assert code == 0, f"l'archive re-scellée est valide pour BagIt : {erreur!r}"
    lu = _norme(sortie)
    assert "integrite seulement" in lu and not _REVENDIQUE.search(lu), (
        f"sans ancre, une archive re-scellée avec son .anchor est « authentifiée » : "
        f"{sortie!r}"
    )

    code, sortie, _ = _cli(
        "archive", "verify", str(destination), "--anchor", str(voisine)
    )
    lu = _norme(sortie)
    authentifiee = code == 0 and "integrite seulement" not in lu
    assert not authentifiee, (
        "le fichier voisin <archive>.anchor, réécrit avec l'archive, est compté "
        f"comme une authentification : {sortie!r}"
    )

    code, sortie, erreur = _cli(
        "archive", "verify", str(destination), "--anchor", publiee
    )
    assert code != 0, "l'ancre publiée avant l'attaque ne refuse pas l'archive altérée"
    assert not _REVENDIQUE.search(_norme(sortie)), sortie


def _revendique_l_authenticite(objet: object) -> bool:
    """La capacité ``app`` dit-elle « authentifiée » ? Le contrat ne nomme pas le
    champ : on lit un attribut public dont le nom contient ``authentic``/``anchor``/
    ``ancre`` (booléen, ou texte). Absent : ``ContratNonImplemente``."""
    noms = [
        n
        for n in dir(objet)
        if not n.startswith("_") and re.search(r"authentic|anchor|ancre", n, re.I)
    ]
    valeurs = [(n, getattr(objet, n)) for n in noms if not callable(getattr(objet, n))]
    if not valeurs:
        raise ContratNonImplemente(
            "l'archive ouverte n'expose pas si l'authenticité a été vérifiée "
            "(CONTRATS.md § 2.3, « Intégrité ≠ authenticité » : « verify … conclut "
            "intégrité seulement ») : aucun attribut public dont le nom contient "
            "authentic/anchor/ancre"
        )
    for _nom, valeur in valeurs:
        if isinstance(valeur, bool):
            if valeur:
                return True
        elif isinstance(valeur, str) and _REVENDIQUE.search(_norme(valeur)):
            return True
        elif valeur not in (None, False, "", 0):
            return True
    return False


def test_authenticite__app_ne_revendique_l_authenticite_qu_avec_une_ancre_egale(
    tmp_path: Path,
) -> None:
    """Capacité ``app`` (``Archive.open``, ce que la CLI appelle) : sans ancre, même
    avec un ``<archive>.anchor`` voisin cohérent (juste après le scellement, puis
    après une altération re-scellée), l'archive ouverte ne se dit **pas**
    authentifiée ; avec l'ancre égale, elle l'est ; avec une ancre différente,
    ``CinocError``."""
    _, destination, archive = _sceller_campagne(tmp_path)
    ancre = archive.root_fingerprint
    assert not _revendique_l_authenticite(ouvrir(destination)), (
        "ouverte sans ancre, l'archive se dit authentifiée"
    )
    assert _revendique_l_authenticite(ouvrir(destination, anchor=ancre)), (
        "ouverte avec l'ancre égale, l'archive ne se dit pas authentifiée"
    )
    with pytest.raises(CinocError):
        ouvrir(destination, anchor="f" * 64)
    _alterer_et_resceller(destination)
    assert not _revendique_l_authenticite(ouvrir(destination)), (
        "l'archive altérée et re-scellée, avec son .anchor voisin réécrit, est "
        "authentifiée sans ancre fournie"
    )
    with pytest.raises(CinocError):
        ouvrir(destination, anchor=ancre)


# --------------------------------------------------------------------------
# Arbitrage « coûts »
# --------------------------------------------------------------------------


def _usages_hors_etapes(valeur: Any) -> list[Mapping[str, Any]]:
    """Tous les objets qui portent ``tokens_in`` (un ``ResourceUsage``) **hors des
    lignes par étape** (clé ``steps``) : les grandeurs publiées au niveau de l'unité,
    du pipeline ou du run, quel que soit leur nom."""
    trouves: list[Mapping[str, Any]] = []
    if isinstance(valeur, dict):
        if "tokens_in" in valeur:
            trouves.append(valeur)
        for cle, sous in valeur.items():
            if cle != "steps":
                trouves.extend(_usages_hors_etapes(sous))
    elif isinstance(valeur, list):
        for sous in valeur:
            trouves.extend(_usages_hors_etapes(sous))
    return trouves


def _deux_runs_dont_le_second_relit(tmp_path: Path) -> tuple[Any, Any, Path, Any]:
    """R1 : ``a`` (100 jetons) réussit, ``b`` (7) échoue. R2 (``resume``) : ``a`` est
    relue, ``b`` exécutée. Rend ``(spec, briques, cache, données de R2)``."""
    etat = {"echoue": True}
    a = Brique("ce_a", texte("A"), usage=ResourceUsage(tokens_in=100))
    b = Brique(
        "ce_b",
        lambda appel: echoue("quota dépassé")(appel) if etat["echoue"] else "B",
        in_type=T.RAW_TEXT,
        out_type=T.CORRECTED_TEXT,
        usage=ResourceUsage(tokens_in=7),
    )
    dossier = tmp_path / "corpus"
    dossier.mkdir()
    base = spec(
        corpus(dossier, {"d1": "A"}),
        [pipeline("p", etape("a", a), etape("b", b))],
        [],
    )
    cache = tmp_path / "cache"
    lancer(avec_run_id(base, "R1"), [a, b], cache=cache)
    etat["echoue"] = False
    resultat = lancer(avec_run_id(base, "R2"), [a, b], cache=cache, mode="resume")
    return base, [a, b], cache, json.loads(resultat.model_dump_json())


def test_couts__deux_grandeurs_publiees_historique_et_engage_de_valeur_exacte(
    tmp_path: Path,
) -> None:
    """Arbitrage « Coûts » : « les coûts historiques de production des observations
    réutilisées et les coûts réellement engagés pendant le nouveau run sont deux
    grandeurs publiées séparément, jamais additionnées ». Le test A12 existant écarte
    la **somme** (107) ; celui-ci exige les **deux grandeurs**, hors des lignes par
    étape, avec leur valeur exacte : 100 jetons historiques (``a``, produite par R1,
    relue) et 7 engagés (``b``, exécutée par R2) — chacune dans son propre objet, le
    nom du champ n'étant pas fixé par le contrat. Oracle : la somme, par type de
    ligne, des lignes d'étape du même JSON (``reread`` vrai : 100 ; faux : 7)."""
    _, _, _, donnees = _deux_runs_dont_le_second_relit(tmp_path)
    (ligne,) = donnees["usage"]
    relues = sum(e["usage"]["tokens_in"] or 0 for e in ligne["steps"] if e["reread"])
    executees = sum(
        e["usage"]["tokens_in"] or 0 for e in ligne["steps"] if not e["reread"]
    )
    assert (relues, executees) == (100, 7), "mise en scène incohérente"
    publiees = sorted(
        u["tokens_in"] for u in _usages_hors_etapes(donnees) if u["tokens_in"]
    )
    assert 107 not in publiees, f"un total mêlé de 107 jetons est publié : {publiees}"
    assert publiees == [7, 100], (
        "le résultat ne publie pas, hors des lignes par étape, les deux grandeurs "
        f"distinctes (100 historiques, 7 engagés) : valeurs trouvées {publiees}"
    )


def test_couts__un_run_qui_ne_fait_que_relire_n_engage_rien(tmp_path: Path) -> None:
    """Arbitrage « Coûts » : une reprise qui relit **toutes** ses étapes n'a rien
    engagé : la grandeur « engagé pendant ce run » est nulle (``None`` ou 0) — elle ne
    reprend pas le coût historique —, et le coût historique reste publié (> 0), à côté,
    comme une autre grandeur."""
    base, briques, cache, _ = _deux_runs_dont_le_second_relit(tmp_path)
    troisieme = lancer(avec_run_id(base, "R3"), briques, cache=cache, mode="resume")
    donnees = json.loads(troisieme.model_dump_json())
    (ligne,) = donnees["usage"]
    assert all(e["reread"] for e in ligne["steps"]), (
        "mise en scène : R3 doit tout relire"
    )
    jetons = [u["tokens_in"] for u in _usages_hors_etapes(donnees)]
    assert any(j in (None, 0) for j in jetons), (
        f"aucune grandeur « engagé pendant ce run » nulle : {jetons} "
        "(le coût historique est publié comme coût du run)"
    )
    assert any((j or 0) >= 100 for j in jetons), (
        f"le coût historique n'est plus publié : {jetons}"
    )


# --------------------------------------------------------------------------
# Arbitrage « quatre opérations distinctes »
# --------------------------------------------------------------------------


def _moteurs_comptes(
    sorties_1: Mapping[str, str] = SORTIES_1, sorties_2: Mapping[str, str] = SORTIES_2
) -> tuple[list[Brique], Any]:
    briques = [
        Brique("ce_moteur_1", par_document(sorties_1)),
        Brique("ce_moteur_2", par_document(sorties_2)),
    ]
    return briques, registre(*briques)


def _appels(briques: list[Brique]) -> int:
    return sum(len(b.appels) for b in briques)


def _operation_qui_reexecute(archive: Any) -> Any:
    """La méthode d'``Archive`` qui rappelle les moteurs : le contrat nomme
    ``rescore`` et ``reproduce`` mais pas la quatrième opération. Toute autre méthode
    publique qui prend ``registry``."""
    candidates = sorted(
        nom
        for nom, f in inspect.getmembers(classe_archive(), inspect.isfunction)
        if not nom.startswith("_")
        and nom not in {"rescore", "reproduce"}
        and "registry" in inspect.signature(f).parameters
    )
    if not candidates:
        raise ContratNonImplemente(
            "aucune opération d'Archive ne réexécute les moteurs (CONTRATS.md § 2.3, "
            "« Quatre opérations distinctes » : *réexécution des moteurs* : nouvelles "
            "sorties) : seules `rescore` et `reproduce` prennent `registry`"
        )
    return getattr(archive, candidates[0])


def test_operations__reproduction_metrologique_n_appelle_aucun_moteur(
    tmp_path: Path,
) -> None:
    """Arbitrage « Quatre opérations » : la *reproduction métrologique* est, sous le
    **même** protocole, l'égalité **stricte** des statistiques suffisantes et des
    agrégats **recalculés depuis les sorties archivées** — aucun moteur n'est appelé.
    Les moteurs fournis comptent leurs appels : zéro ; documents (statistiques,
    scalaires, ``observation_id``) et pipelines (agrégats) strictement égaux à ceux du
    run d'origine ; ``ProtocolDefinition`` inchangée."""
    campagne, destination, _ = _sceller_campagne(tmp_path)
    briques, moteurs = _moteurs_comptes()
    archive = ouvrir(destination)
    avant = octets_de(destination)
    reproduit = json.loads(archive.reproduce(registry=moteurs).model_dump_json())
    assert _appels(briques) == 0, (
        f"la reproduction métrologique a appelé les moteurs "
        f"({_appels(briques)} appels) : c'est une réexécution"
    )
    original = campagne.donnees
    for partie in ("documents", "pipelines"):
        assert canon(reproduit[partie]) == canon(original[partie]), (
            f"les {partie} reproduits diffèrent de ceux de l'original"
        )
    assert canon(reproduit["manifest"]["protocol"]) == canon(
        original["manifest"]["protocol"]
    )
    assert octets_de(destination) == avant, "la reproduction a écrit dans l'archive"


def test_operations__reevaluation_cite_l_empreinte_racine_dans_derived_from(
    tmp_path: Path,
) -> None:
    """Arbitrage « Quatre opérations » et « Précisions » : une *réévaluation* (nouveau
    protocole) porte ``RunManifest.derived_from`` = **l'empreinte racine** de
    l'archive source (``sha256`` du ``tagmanifest``, ``hashlib``) — le champ nommé,
    non « quelque part dans le JSON » (le test de la réévaluation cherche la chaîne
    partout) ; aucun moteur n'est appelé ; de nouvelles identités d'observation."""
    campagne, destination, _ = _sceller_campagne(tmp_path)
    racine = empreinte_racine(destination)
    briques, moteurs = _moteurs_comptes()
    vue = campagne.spec.evaluation.views[0].model_copy(
        update={"normalization_profile": "caseless"}
    )
    autre = campagne.spec.model_copy(
        update={"evaluation": EvaluationSpec(views=(vue,))}
    )
    resultat = json.loads(
        ouvrir(destination).rescore(registry=moteurs, spec=autre).model_dump_json()
    )
    assert _appels(briques) == 0, "la réévaluation a appelé un moteur"
    assert resultat["manifest"].get("derived_from") == racine, (
        "RunManifest.derived_from ne vaut pas l'empreinte racine de l'archive source : "
        f"{resultat['manifest'].get('derived_from')!r} ≠ {racine!r}"
    )
    assert campagne.donnees["manifest"].get("derived_from") in (None, ""), (
        "le run d'origine, qui ne dérive d'aucune archive, déclare une filiation"
    )


def test_operations__reexecution_rappelle_les_moteurs_et_rend_de_nouvelles_sorties(
    tmp_path: Path,
) -> None:
    """Arbitrage « Quatre opérations » : la *réexécution des moteurs* produit de
    **nouvelles sorties** ; aucune identité n'est promise (moteur stochastique). Des
    moteurs qui, cette fois, écrivent autre chose (``zzzzzzzzzz``) : chacun est appelé
    une fois par document, le résultat porte **leurs** sorties (les CER de l'archive
    ne sont pas rejoués), aucune étape n'est relue, et l'archive n'est pas écrite."""
    campagne, destination, _ = _sceller_campagne(tmp_path)
    autres = {"d1": "zzzzzzzzzz", "d2": "zzzzzzzzzz"}
    briques, moteurs = _moteurs_comptes(autres, autres)
    archive = ouvrir(destination)
    avant = octets_de(destination)
    operation = _operation_qui_reexecute(archive)
    resultat = json.loads(operation(registry=moteurs).model_dump_json())
    assert [len(b.appels) for b in briques] == [2, 2], (
        f"les moteurs n'ont pas été rappelés une fois par document : "
        f"{[b.documents for b in briques]}"
    )
    assert canon(resultat["documents"]) != canon(campagne.donnees["documents"]), (
        "la réexécution rend les observations de l'archive : ses moteurs n'ont pas "
        "produit de nouvelles sorties"
    )
    assert not any(
        e["reread"] for ligne in resultat["usage"] for e in ligne["steps"]
    ), "une étape de la réexécution a été relue au lieu d'être exécutée"
    assert octets_de(destination) == avant, "la réexécution a écrit dans l'archive"


def _paragraphe_de_l_archive(guide: str) -> str:
    """Le paragraphe du guide qui décrit l'archive (celui qui nomme
    ``cinoc archive seal``)."""
    for bloc in re.split(r"\n\s*\n", guide):
        if "cinoc archive seal" in bloc and "tagmanifest" in bloc:
            return bloc
    raise AssertionError("docs/guide.md : aucun paragraphe ne décrit l'archive scellée")


#: Les quatre notions, en français et en anglais (le guide est en anglais, la CLI en
#: français) ; le texte est normalisé (sans accents, tirets réduits).
NOTIONS = {
    "relecture": r"relecture|re ?read(ing)?\b|read ?back",
    "reproduction métrologique": (
        r"reproduction (\w+ ){0,2}metrologique|metrologique(al)? reproduc"
        r"|metrological (\w+ ){0,2}reproduc|reproduc\w* (\w+ ){0,3}metrolog"
    ),
    "réévaluation": r"reevaluation|re ?evaluat|reevaluer|re ?scor",
    "réexécution": r"reexecution|re ?execut|\bre ?run\b|reexecuter",
}


@pytest.mark.parametrize("notion", NOTIONS)
def test_operations__le_guide_nomme_chacune_des_quatre_notions(notion: str) -> None:
    """Arbitrage « Quatre opérations distinctes » : le guide, dans le paragraphe de
    l'archive, nomme la notion — l'archive n'offre pas « trois opérations » dont deux
    se confondent."""
    guide = (RACINE_DEPOT / "docs" / "guide.md").read_text("utf-8")
    paragraphe = _norme(_paragraphe_de_l_archive(guide))
    assert re.search(NOTIONS[notion], paragraphe), (
        f"le paragraphe du guide sur l'archive ne nomme pas la notion « {notion} »"
    )


@pytest.mark.parametrize("notion", NOTIONS)
def test_operations__cinoc_archive_help_nomme_chacune_des_quatre_notions(
    notion: str,
) -> None:
    """Arbitrage « Quatre opérations distinctes » : ``cinoc archive --help`` nomme la
    notion (sa propre aide, pas celle d'un verbe)."""
    code, sortie, erreur = _cli("archive", "--help")
    assert code == 0, erreur
    assert re.search(NOTIONS[notion], _norme(sortie)), (
        f"`cinoc archive --help` ne nomme pas la notion « {notion} » : {sortie!r}"
    )


# --------------------------------------------------------------------------
# Arbitrage « dépendance bagit » : stabilité d'installation
# --------------------------------------------------------------------------

_SONDE_BAGIT = """
import base64, hashlib, importlib.metadata as m, json, sys
import bagit
actuel = base64.urlsafe_b64encode(
    hashlib.sha256(open(bagit.__file__, 'rb').read()).digest()).rstrip(b'=').decode()
proprietaires = sorted(set(m.packages_distributions().get('bagit', [])))
attendu = None
try:
    for f in m.distribution('bagit').files or ():
        if f.name == 'bagit.py' and '..' not in f.parts and f.hash is not None:
            attendu = f.hash.value
except m.PackageNotFoundError:
    pass
print(json.dumps({'fichier': bagit.__file__, 'proprietaires': proprietaires,
                  'actuel': actuel, 'attendu': attendu}))
"""


def test_bagit__le_module_importe_vient_de_la_distribution_bagit() -> None:
    """Arbitrage « bagit » : « dans l'environnement de Cinoc, le module ``bagit``
    importé provient de la distribution ``bagit`` (pas d'``ocrd-fork-bagit``) ».
    Oracle : le ``RECORD`` de la distribution ``bagit`` (hachage de ``bagit.py``) égale
    celui du fichier que **le module importé** (processus neuf, ``-I``) a réellement sur
    disque ; et **seule** ``bagit`` déclare ce module."""
    fait = subprocess.run(
        [sys.executable, "-I", "-c", _SONDE_BAGIT],
        capture_output=True,
        text=True,
        check=False,
    )
    assert fait.returncode == 0, f"`import bagit` échoue : {fait.stderr[-800:]}"
    sonde = json.loads(fait.stdout.splitlines()[-1])
    assert sonde["attendu"] is not None, (
        "la distribution `bagit` n'est pas installée (ou son RECORD ne hache pas "
        "bagit.py) : Cinoc la déclare dépendance"
    )
    assert sonde["actuel"] == sonde["attendu"], (
        f"{sonde['fichier']} n'est pas le fichier de la distribution `bagit` : une "
        f"autre distribution l'a réécrit ({sonde['proprietaires']})"
    )
    assert sonde["proprietaires"] == ["bagit"], (
        f"le module `bagit` est déclaré par {sonde['proprietaires']} : "
        "deux distributions fournissent le même module"
    )


def test_bagit__aucune_distribution_n_ecrit_un_fichier_d_une_autre() -> None:
    """Arbitrage « bagit » : « la stabilité de l'installation (aucune distribution ne
    réécrit le module d'une autre) ». Oracle indépendant : le ``RECORD`` de **chaque**
    distribution installée dans l'environnement de Cinoc ; aucun fichier ``.py``,
    ``.so`` ou ``.pyd`` n'est listé par deux distributions."""
    proprietaires: dict[str, set[str]] = defaultdict(set)
    for distribution in importlib.metadata.distributions():
        nom = str(distribution.metadata["Name"])
        for fichier in distribution.files or ():
            if fichier.suffix in {".py", ".so", ".pyd"} and ".." not in fichier.parts:
                proprietaires[str(fichier)].add(nom)
    doubles = {f: sorted(n) for f, n in proprietaires.items() if len(n) > 1}
    assert not doubles, (
        "des fichiers sont écrits par deux distributions de l'environnement de Cinoc "
        f"(le dernier installé écrase l'autre) : {dict(list(doubles.items())[:4])}"
    )


def test_bagit__dinglehopper_et_ocrd_sont_isoles_de_l_environnement_de_cinoc() -> None:
    """Arbitrage « bagit » : « dinglehopper et OCR-D (qui tirent ``ocrd-fork-bagit``)
    sont **isolés dans l'environnement des oracles**, un venv séparé ». Aucune de ces
    distributions n'est installée dans l'environnement de la suite principale."""
    presentes = []
    for nom in ("ocrd-fork-bagit", "ocrd", "dinglehopper"):
        try:
            importlib.metadata.distribution(nom)
        except importlib.metadata.PackageNotFoundError:
            continue
        presentes.append(nom)
    assert not presentes, (
        f"{presentes} installée(s) dans l'environnement de Cinoc : elles vivent dans "
        "l'environnement des oracles (venv séparé, invoqué par sous-processus)"
    )


def test_bagit__pip_check_est_propre_dans_l_environnement_de_cinoc() -> None:
    """Arbitrage « bagit » : « ``pip check`` propre dans chaque environnement » (ici,
    celui de Cinoc)."""
    fait = subprocess.run(
        [sys.executable, "-m", "pip", "check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert fait.returncode == 0, f"pip check : {fait.stdout.strip()[:800]}"


_ORACLES = re.compile(r"^(dinglehopper|ocrd)(?:$|[._])")
_IMPORTS_DYNAMIQUES = {"importorskip", "import_module", "find_spec", "__import__"}


def _imports_d_oracles_en_processus(chemin: Path) -> list[str]:
    arbre = ast.parse(chemin.read_text("utf-8"), filename=str(chemin))
    trouves: list[str] = []
    appelle_import_dynamique = False
    constantes: list[tuple[int, str]] = []
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Import):
            trouves += [
                f"l.{noeud.lineno} import {a.name}"
                for a in noeud.names
                if _ORACLES.match(a.name)
            ]
        elif isinstance(noeud, ast.ImportFrom):
            if noeud.level == 0 and noeud.module and _ORACLES.match(noeud.module):
                trouves.append(f"l.{noeud.lineno} from {noeud.module} import …")
        elif isinstance(noeud, ast.Call):
            appelee = noeud.func
            nom = (
                appelee.attr
                if isinstance(appelee, ast.Attribute)
                else getattr(appelee, "id", "")
            )
            if nom in _IMPORTS_DYNAMIQUES:
                appelle_import_dynamique = True
                premier = noeud.args[0] if noeud.args else None
                if (
                    isinstance(premier, ast.Constant)
                    and isinstance(premier.value, str)
                    and _ORACLES.match(premier.value)
                ):
                    trouves.append(f"l.{noeud.lineno} {nom}({premier.value!r})")
        elif (
            isinstance(noeud, ast.Constant)
            and isinstance(noeud.value, str)
            and _ORACLES.match(noeud.value)
        ):
            constantes.append((noeud.lineno, noeud.value))
    if appelle_import_dynamique and not trouves:
        # ``import_module(nom)`` où ``nom`` vient d'un paramètre de test : le nom de
        # l'oracle figure dans une constante du même fichier.
        trouves += [f"l.{n} import dynamique de {v!r}" for n, v in constantes]
    return trouves


def _modules_de_tests_charges_par_pytest() -> list[Path]:
    """Les fichiers de ``tests/`` que **pytest charge dans son processus** : les
    modules de test et ``conftest.py``, et tout module de ``tests/`` qu'ils importent
    (fermeture, imports absolus ``tests.…`` et relatifs). Un script que le test lance
    **par chemin** dans un autre interpréteur (un ouvrier d'oracle) n'en fait pas
    partie : il s'exécute dans l'environnement des oracles."""
    racine = RACINE_DEPOT / "tests"

    def fichiers(base: Path, pointe: str) -> list[Path]:
        chemin = base.joinpath(*pointe.split(".")) if pointe else base
        return [
            c
            for c in (chemin.with_suffix(".py"), chemin / "__init__.py")
            if c.is_file()
        ]

    pile = [
        p
        for p in racine.rglob("*.py")
        if p.name.startswith("test_") or p.name == "conftest.py"
    ]
    vus: set[Path] = set()
    while pile:
        chemin = pile.pop().resolve()
        if chemin in vus:
            continue
        vus.add(chemin)
        for noeud in ast.walk(ast.parse(chemin.read_text("utf-8"))):
            if isinstance(noeud, ast.Import):
                cibles = [
                    f
                    for a in noeud.names
                    if a.name.startswith("tests.")
                    for f in fichiers(RACINE_DEPOT, a.name)
                ]
            elif isinstance(noeud, ast.ImportFrom):
                base = RACINE_DEPOT
                if noeud.level:
                    base = chemin.parent
                    for _ in range(noeud.level - 1):
                        base = base.parent
                module = noeud.module or ""
                if noeud.level or module.startswith("tests"):
                    cibles = fichiers(base, module) + [
                        f
                        for a in noeud.names
                        for f in fichiers(base, f"{module}.{a.name}".strip("."))
                    ]
                else:
                    cibles = []
            else:
                continue
            pile += cibles
    return sorted(vus)


def test_bagit__aucun_test_n_importe_un_oracle_en_processus() -> None:
    """Arbitrage « bagit » : les oracles dinglehopper/OCR-D s'invoquent **par
    sous-processus** de l'environnement des oracles ; aucun module que pytest charge
    (tests, ``conftest``, leurs aides) ne les importe dans son processus (``ast`` :
    ``import``, ``from … import``, ``importorskip``/``import_module``/``find_spec``
    d'un nom ``dinglehopper*`` ou ``ocrd*``). Ce fichier est exclu (il en parle)."""
    ce_fichier = Path(__file__).resolve()
    fautifs: dict[str, list[str]] = {}
    for chemin in _modules_de_tests_charges_par_pytest():
        if chemin == ce_fichier:
            continue
        trouves = _imports_d_oracles_en_processus(chemin)
        if trouves:
            fautifs[str(chemin.relative_to(RACINE_DEPOT))] = trouves[:3]
    assert not fautifs, (
        "des modules chargés par pytest importent dinglehopper/OCR-D dans son "
        f"processus (sous-processus de l'environnement des oracles exigé) : {fautifs}"
    )


def test_bagit__l_environnement_des_oracles_est_defini() -> None:
    """Arbitrage « bagit » : l'environnement des oracles est un venv **à part**. Si
    rien dans le dépôt ne le définit — aucun fichier hors tests adversariaux et notes
    qui mentionne dinglehopper **et** la création d'un ``venv`` —, ce test échoue en le
    disant. (Le contrat ne dit pas *où* : Makefile, workflow, script, requirements.)"""
    ignores = {".git", ".ruff_cache", ".mypy_cache", "__pycache__", "adversarial"}
    definitions = []
    for chemin in sorted(RACINE_DEPOT.rglob("*")):
        relatif = chemin.relative_to(RACINE_DEPOT)
        if (
            not chemin.is_file()
            or relatif.parts[0] in {"cinoc", "docs", "tests"} - {"tests"}
            or set(relatif.parts) & ignores
            or "fixtures" in relatif.parts
            or any(p.endswith((".egg-info", "venv")) for p in relatif.parts)
            or chemin.suffix in {".pyc", ".woff2", ".png", ".md"}
        ):
            continue
        try:
            contenu = chemin.read_text("utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if "dinglehopper" in contenu and re.search(r"\bvenv\b", contenu):
            definitions.append(str(relatif))
    assert definitions, (
        "l'environnement des oracles n'est pas défini : aucun fichier du dépôt (hors "
        "tests adversariaux, docs et sources) ne mentionne dinglehopper avec la "
        "création d'un venv séparé"
    )


# --------------------------------------------------------------------------
# Arbitrage « mémoïsation » : un fichier modifié pendant un run
# --------------------------------------------------------------------------

_MODIFICATION = """\
        _cible = os.environ.get("CE_MODIFIER")
        if _cible and context.document_id == os.environ.get("CE_MODIFIER_DOC"):
            with open(_cible, "a", encoding="utf-8") as _fichier:
                _fichier.write("# modifié pendant le run\\n")
"""

_LIMITE = re.compile(r"m[ée]mo[iï]s|memoi[sz]|limite|limitation|caveat", re.I)


def _limite_publiee(manifeste: Any) -> list[str]:
    """Les clés ou valeurs textuelles du manifeste qui disent une limite de mémoïsation
    (le contrat n'en fixe pas le nom : « ou la limite est publiée »)."""
    trouvees: list[str] = []
    if isinstance(manifeste, dict):
        for cle, valeur in manifeste.items():
            if _LIMITE.search(str(cle)) and valeur not in (None, "", [], {}):
                trouvees.append(str(cle))
            trouvees += _limite_publiee(valeur)
    elif isinstance(manifeste, list):
        for valeur in manifeste:
            trouvees += _limite_publiee(valeur)
    elif isinstance(manifeste, str) and _LIMITE.search(manifeste):
        trouvees.append(manifeste[:80])
    return trouvees


@pytest.mark.parametrize(
    "pendant",
    [
        pytest.param("d1", id="entre-deux-documents"),
        pytest.param("d2", id="pendant-le-dernier-document"),
    ],
)
def test_memoisation__un_fichier_de_la_fermeture_modifie_pendant_le_run_est_detecte(
    tmp_path: Path, pendant: str
) -> None:
    """Arbitrage « Coût de l'identité calculée » : « la mémoïsation n'affaiblit jamais
    silencieusement l'intégrité : toute empreinte mémoïsée a une portée écrite, et un
    fichier modifié pendant la portée est détecté (… au moins en fin de run) ou la
    limite est publiée ». Une brique tierce **modifie ``ce_pkg/profond.py``** (dans sa
    fermeture statique) pendant son exécution sur ``pendant`` ; deux documents ; le run
    se déroule dans un processus neuf. Le comportement observable, sans figer le
    mécanisme — le run est correct si **l'un** de ces faits tient :

    - le run s'arrête sur une ``CinocError`` ;
    - la définition enregistrée pour le document suivant (ou pour le dernier) n'est
      plus celle du premier, ou contient l'empreinte **du fichier tel qu'il est sur
      disque** (``hashlib``) : le fichier a été re-haché ;
    - le manifeste publie la limite (une clé ou un texte de mémoïsation/limite).

    Sinon, le record du document suivant affirme une définition que le disque ne
    porte plus, en silence."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    brique = scenario.paquets / "ce_pkg" / "brique.py"
    ancre = "        chemin = workspace_artifact_path("
    source = brique.read_text(encoding="utf-8")
    assert ancre in source, "la brique d'essai a changé de forme"
    brique.write_text(source.replace(ancre, _MODIFICATION + ancre, 1), encoding="utf-8")
    cible = scenario.paquets / "ce_pkg" / "profond.py"
    avant = sha_fichier(cible)

    execution = scenario.lancer(
        env={"CE_MODIFIER": str(cible), "CE_MODIFIER_DOC": pendant}
    )

    disque = sha_fichier(cible)
    assert disque != avant, "mise en scène : la brique n'a pas modifié le fichier"
    if execution.erreur is not None:
        assert execution.erreur["message"], "le run échoue sans dire pourquoi"
        return
    premier = execution.definition("a", "d1")
    dernier = execution.definition("a", "d2")
    rehache = canon(premier) != canon(dernier) or contient_empreinte(dernier, disque)
    limite = _limite_publiee(execution.resultat["manifest"])
    assert rehache or limite, (
        f"profond.py a été modifié pendant le run ({pendant}) : les records des deux "
        f"documents portent la même définition, sans l'empreinte du fichier actuel "
        f"({disque[:12]}…), le run ne s'arrête pas et le manifeste ne publie aucune "
        "limite de la mémoïsation — la modification passe en silence"
    )
