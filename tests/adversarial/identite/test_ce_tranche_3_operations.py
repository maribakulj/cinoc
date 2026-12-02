"""Tranche 3 · les trois opérations sur une archive (§ 2.3 d, tableau ; I4, I5, A12).

============================  ============  ==========================  ==============
Opération                     Exécute       Résultat exigé              Coûts publiés
============================  ============  ==========================  ==============
Relecture des observations    rien          octets identiques,          historiques,
                                            hors horodatages            attribués à
                                                                        leur run
Reproduction, **définition**  évaluation     mêmes statistiques et       coûts du rejeu
identique                     (+ moteurs    scalaires, **quel que soit  séparés
                              en rejeu)     l'environnement** ;
                                            l'écart est publié
Réévaluation, nouvelle        évaluation    nouvelles identités avec    aucun coût
définition                                  filiation, jamais sous      moteur
                                            l'identité d'origine
============================  ============  ==========================  ==============

A12 (historique/rejeu) : « coûts historiques jamais additionnés aux coûts du rejeu ».

Le contrat ne dit pas **où** le ``RunResult`` publie la séparation des coûts, ni la
filiation, ni l'écart d'environnement. Les tests ne devinent pas de champ : la
séparation se lit par ce qui ne doit **exister nulle part** dans le JSON publié (un
total qui additionne deux runs) ; la filiation par la présence de l'empreinte racine
de l'archive d'origine ; l'écart d'environnement par la différence des environnements
de protocole publiés (``protocol_environment``, forme attendue de ``_identite``).

Origine : ``test_reprise_autre_code__resultat_dit_la_version_de_chaque_unite``,
``test_alias_modele__reprise_apres_bascule…`` (C18, provenance par unité),
``k4_protocole_depend_de_la_plateforme.py`` ; le reste est nouveau.
"""

from __future__ import annotations

import json
import shutil
import socket
from pathlib import Path
from typing import Any

import pytest

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.evaluation import EvaluationSpec
from cinoc.domain.usage import ResourceUsage
from tests.adversarial.applicabilite_echecs._kit import corpus, spec
from tests.adversarial.identite._identite import (
    Brique,
    Scenario,
    avec_run_id,
    canon,
    echoue,
    ecrire_paquet,
    empreinte_racine,
    etape,
    identifiants_d_observation,
    json_sans_horodatage,
    lancer,
    monter_campagne,
    octets_de,
    ouvrir,
    pipeline,
    publie,
    reevaluer,
    registre_qui_ne_doit_rien_executer,
    relire,
    sceller,
    texte,
)

pytestmark = pytest.mark.tranche("3")

T = ArtifactType


def _campagne_scellee(tmp_path: Path) -> tuple[Any, Path, Any]:
    campagne = monter_campagne(tmp_path / "campagne")
    destination = tmp_path / "archive"
    archive = sceller(
        cache=campagne.cache,
        spec=campagne.spec,
        resultat=campagne.resultat,
        destination=destination,
    )
    return campagne, destination, archive


# --------------------------------------------------------------------------
# Relecture
# --------------------------------------------------------------------------


def test_relecture__octets_identiques_hors_horodatages_et_sans_executer(
    tmp_path: Path,
) -> None:
    """I4, § 2.3 d : la relecture des observations n'exécute **rien** et rend des
    octets identiques à ceux du run d'origine, hors horodatages. Le résultat relu est
    aussi **celui que le sac contient** (``data/run_result.json``) : on ne le
    reconstruit pas à la lecture."""
    campagne, destination, _ = _campagne_scellee(tmp_path)
    archive = ouvrir(destination)
    relu = relire(archive)
    assert json_sans_horodatage(relu) == json_sans_horodatage(campagne.donnees), (
        "la relecture ne rend pas le RunResult du run d'origine"
    )
    stocke = json.loads((destination / "data" / "run_result.json").read_text("utf-8"))
    assert canon(relu) == canon(stocke)
    rescore = reevaluer(archive, registre=registre_qui_ne_doit_rien_executer())
    assert canon(json.loads(rescore.model_dump_json())["documents"]) == canon(
        campagne.donnees["documents"]
    )


def test_archive__relecture_autonome_ni_reseau_ni_corpus(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F6 : la relecture est **autonome**. Le corpus et le cache d'origine sont
    supprimés, le réseau est coupé (toute résolution ou connexion est notée) :
    l'archive se lit, se relit (octets identiques hors horodatages) et se ré-évalue
    sans exécuter de moteur, avec les mêmes observations."""
    campagne, destination, _ = _campagne_scellee(tmp_path)
    original = campagne.donnees
    shutil.rmtree(campagne.dossier / "corpus")
    shutil.rmtree(campagne.cache)
    tentatives: list[str] = []

    def refuse(*args: object, **_kwargs: object) -> None:
        tentatives.append(str(args[:2]))
        raise OSError("réseau coupé par le test")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    archive = ouvrir(destination)
    assert json_sans_horodatage(relire(archive)) == json_sans_horodatage(original)
    rescore = reevaluer(archive, registre=registre_qui_ne_doit_rien_executer())
    assert canon(json.loads(rescore.model_dump_json())["documents"]) == canon(
        original["documents"]
    )
    assert not tentatives, f"la relecture a tenté le réseau : {tentatives[:3]}"


# --------------------------------------------------------------------------
# A12 · coûts historiques et coûts du rejeu
# --------------------------------------------------------------------------


def _objets(valeur: Any):  # noqa: ANN202
    if isinstance(valeur, dict):
        yield valeur
        for sous in valeur.values():
            yield from _objets(sous)
    elif isinstance(valeur, list):
        for sous in valeur:
            yield from _objets(sous)


def test_cout__les_couts_historiques_ne_s_additionnent_pas_a_ceux_du_rejeu(
    tmp_path: Path,
) -> None:
    """A12, § 2.3 d : ``a`` (100 jetons) est payée au run R1 ; ``b`` échoue. Reprise
    au run R2 : ``a`` est **relue** (100 jetons, produits en R1), ``b`` est exécutée
    (7 jetons, produits en R2). Chaque étape garde son coût et son run d'origine ; et
    **aucun total publié n'additionne les deux** (107) — un coût historique n'est pas
    un coût de ce run. Le contrat ne dit pas où vit la séparation : le test cherche
    le total mêlé dans tout le JSON du résultat."""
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
    donnees = json.loads(resultat.model_dump_json())
    (ligne,) = donnees["usage"]
    etapes = {e["step_id"]: e for e in ligne["steps"]}
    assert etapes["a"]["reread"] is True and etapes["a"]["produced_in"][0] == "R1"
    assert etapes["a"]["usage"]["tokens_in"] == 100
    assert etapes["b"]["reread"] is False and etapes["b"]["produced_in"][0] == "R2"
    assert etapes["b"]["usage"]["tokens_in"] == 7
    melanges = [o for o in _objets(donnees) if o.get("tokens_in") == 107]
    assert not melanges, (
        "un total de 107 jetons (100 historiques de R1 + 7 du rejeu R2) est publié : "
        f"{[sorted(o)[:4] for o in melanges][:2]}"
    )


# --------------------------------------------------------------------------
# Reproduction
# --------------------------------------------------------------------------


def test_reproduction__memes_statistiques_quel_que_soit_l_environnement_ecart_publie(
    tmp_path: Path,
) -> None:
    """I5, § 2.3 d : deux runs de la **même** définition dans deux **environnements**
        différents (le second a chargé d'autres extensions compilées : ``scipy.signal``,
    que le premier n'a pas chargée) donnent les mêmes statistiques et les mêmes
    scalaires, bit à bit (arithmétique exacte, P1 canonique) ; leur
    ``ProtocolDefinition`` est la même ; l'écart d'environnement est **publié**.
    Révisé par l'architecte (arbitrage Q4 du 29/11) : ``ProtocolEnvironment`` est
    déterministe (fermeture du protocole résolue par nom) et doit être **égal** ;
    l'écart se publie dans l'environnement du **processus**
    (``RunManifest.environment_sha256``, D9), qui diffère."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    un = scenario.lancer(cache=tmp_path / "c1")
    deux = scenario.lancer(
        cache=tmp_path / "c2",
        precharge=["scipy.signal"],
    )
    for partie in ("documents", "pipelines"):
        assert canon(un.resultat[partie]) == canon(deux.resultat[partie]), (
            f"les {partie} diffèrent d'un environnement à l'autre"
        )
    assert canon(publie(un.resultat, "protocol", "§ 2.3 d")) == canon(
        publie(deux.resultat, "protocol", "§ 2.3 d")
    )
    assert canon(publie(un.resultat, "protocol_environment", "§ 2.3 d")) == canon(
        publie(deux.resultat, "protocol_environment", "§ 2.3 d")
    ), "ProtocolEnvironment dépend de ce que le processus a chargé (Q4)"
    assert publie(un.resultat, "environment_sha256", "D9") != publie(
        deux.resultat, "environment_sha256", "D9"
    ), "l'écart d'environnement du processus n'est pas publié (I5, D9)"


# --------------------------------------------------------------------------
# Réévaluation
# --------------------------------------------------------------------------


def test_reevaluation__nouvelles_identites_avec_filiation_sans_cout_moteur(
    tmp_path: Path,
) -> None:
    """I5, § 2.3 d : la **réévaluation** de l'archive sous une nouvelle définition (un
    autre profil de normalisation) n'exécute aucun moteur (le registre fourni échoue
    s'il en est un), rend de **nouvelles** identités (aucun ``ObservationId`` de
    l'archive d'origine, ``ProtocolDefinition`` différente), cite sa **filiation**
    (l'empreinte racine de l'archive dont elle vient) et **n'écrit pas** dans cette
    archive."""
    campagne, destination, archive = _campagne_scellee(tmp_path)
    avant = octets_de(destination)
    vue = campagne.spec.evaluation.views[0].model_copy(
        update={"normalization_profile": "caseless"}
    )
    autre_spec = campagne.spec.model_copy(
        update={"evaluation": EvaluationSpec(views=(vue,))}
    )
    resultat = reevaluer(
        archive, registre=registre_qui_ne_doit_rien_executer(), spec=autre_spec
    )
    donnees = json.loads(resultat.model_dump_json())
    ids_origine = set(map(canon, identifiants_d_observation(campagne.donnees).values()))
    ids_nouveaux = set(map(canon, identifiants_d_observation(donnees).values()))
    assert ids_nouveaux and not (ids_nouveaux & ids_origine), (
        "la réévaluation reprend des identités de l'archive d'origine"
    )
    assert canon(publie(donnees, "protocol", "§ 2.3 d")) != canon(
        publie(campagne.donnees, "protocol", "§ 2.3 d")
    )
    assert empreinte_racine(destination) in canon(donnees), (
        "la réévaluation ne cite pas l'empreinte racine de l'archive dont elle vient"
    )
    assert octets_de(destination) == avant, (
        "la réévaluation a écrit dans l'archive d'origine"
    )
    assert all(e["reread"] for ligne in donnees["usage"] for e in ligne["steps"]), (
        "une étape a été exécutée pendant la réévaluation"
    )
