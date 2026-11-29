"""Tranche 3 · critère de fin (``CONTRATS.md`` § 5, ligne « 3 · Identité et archive »).

    « Une archive de campagne est scellée, validée, relue et reproduite sous la même
    définition, réseau et corpus retirés. Son empreinte racine est publiée. »

Une campagne synthétique **déterministe** (deux moteurs factices, deux documents ;
``monter_campagne``) est jouée une fois dans un cache, scellée, puis **tout ce qui
n'est pas l'archive est retiré** — le corpus, le cache, le réseau — avant d'être :

1. validée (``bagit.Bag.validate`` comme oracle, puis la lecture de Cinoc avec
   l'ancre), 2. relue (octets identiques hors horodatages), 3. ré-évaluée depuis
   l'archive seule, 4. reproduite : les moteurs sont rejoués sur les entrées de
   l'archive, sous la même ``ProtocolDefinition`` ; mêmes statistiques, mêmes scalaires,
   mêmes ``ObservationId``.

L'empreinte racine est le ``sha256`` du ``tagmanifest`` (``hashlib``) : elle est rendue
au scellement. **Où elle est publiée** — le contrat dit « hors de l'archive », pas où —
est remonté ; le test pose seulement qu'elle est rendue à l'appelant et qu'elle n'est
dans aucun fichier du sac.

F6, relecture autonome : « ni réseau ni corpus » est ici **mesuré** — toute
tentative de résolution ou de connexion est notée et fait échouer le test.
"""

from __future__ import annotations

import json
import shutil
import socket
from pathlib import Path

import pytest

from tests.adversarial.etape._etape import par_document
from tests.adversarial.identite._identite import (
    SORTIES_1,
    SORTIES_2,
    Brique,
    bagit_oracle,
    canon,
    empreinte_racine,
    fichiers_du_sac,
    identifiants_d_observation,
    json_sans_horodatage,
    monter_campagne,
    ouvrir,
    publie,
    reevaluer,
    registre,
    registre_qui_ne_doit_rien_executer,
    relire,
    reproduire,
    sceller,
)

pytestmark = pytest.mark.tranche("3")


def test_cloture__archive_de_campagne_scellee_validee_relue_et_reproduite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    campagne = monter_campagne(tmp_path / "campagne")
    destination = tmp_path / "archive"
    archive = sceller(
        cache=campagne.cache,
        spec=campagne.spec,
        resultat=campagne.resultat,
        destination=destination,
    )
    racine = empreinte_racine(destination)
    publiee = getattr(archive, "root_fingerprint", None)
    assert publiee == racine, (
        "l'empreinte racine rendue au scellement n'est pas le sha256 du tagmanifest : "
        f"{publiee!r} ≠ {racine!r}"
    )
    assert all(
        racine.encode() not in p.read_bytes() for p in fichiers_du_sac(destination)
    )
    bagit_oracle().Bag(str(destination)).validate(fast=False)
    original = campagne.donnees

    # Tout ce qui n'est pas l'archive disparaît : corpus, cache, réseau.
    shutil.rmtree(campagne.dossier / "corpus")
    shutil.rmtree(campagne.cache)
    tentatives: list[str] = []

    def refuse(*args: object, **_kwargs: object) -> None:
        tentatives.append(str(args[:2]))
        raise OSError("réseau coupé par le test")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)

    relue = ouvrir(destination, anchor=racine)  # validée : bagit, refus, ancre
    assert json_sans_horodatage(relire(relue)) == json_sans_horodatage(original), (
        "la relecture ne rend pas les octets du run d'origine"
    )

    reevaluee = reevaluer(relue, registre=registre_qui_ne_doit_rien_executer())
    reevaluee_donnees = json.loads(reevaluee.model_dump_json())
    for partie in ("documents", "pipelines"):
        assert canon(reevaluee_donnees[partie]) == canon(original[partie]), (
            f"la ré-évaluation depuis l'archive seule change les {partie}"
        )

    moteurs = registre(
        Brique("ce_moteur_1", par_document(SORTIES_1)),
        Brique("ce_moteur_2", par_document(SORTIES_2)),
    )
    reproduction = reproduire(relue, registre=moteurs)
    reproduit = json.loads(reproduction.model_dump_json())
    for partie in ("documents", "pipelines"):
        assert canon(reproduit[partie]) == canon(original[partie]), (
            f"la reproduction sous la même définition change les {partie}"
        )
    assert canon(publie(reproduit, "protocol", "§ 2.3 d")) == canon(
        publie(original, "protocol", "§ 2.3 d")
    )
    assert identifiants_d_observation(reproduit) == identifiants_d_observation(
        original
    ), "mêmes sorties, même vérité, même protocole : mêmes ObservationId"
    assert not tentatives, (
        f"une opération de l'archive a tenté le réseau : {tentatives[:3]}"
    )
    assert empreinte_racine(destination) == racine, (
        "l'archive a changé pendant sa lecture"
    )
