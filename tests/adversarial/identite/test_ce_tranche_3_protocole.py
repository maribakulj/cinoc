"""Tranche 3 · protocole, corpus, observation (§ 2.3 d ; I2, I3, I5).

``CONTRATS.md`` § 2.3 d :

- ``ProtocolDefinition`` (portable) = ``H(spec de vue, définition de chaque
  métrique, contenu du profil de normalisation, version Unicode, sha256 de **tous**
  les ``.py`` sur disque de ``cinoc.domain``, ``cinoc.formats``, ``cinoc.evaluation``
  et des profils)`` — il **ne dépend pas** de l'histoire du processus ni du corpus ;
- ``ProtocolEnvironment`` = extensions compilées chargées, leurs versions,
  plateforme ;
- ``CorpusIdentity = H(liste triée de (id, sha256 image, {type: sha256 VT}))``,
  **séparée** (P12) ;
- ``ObservationId = H(sha256 de la sortie notée, sha256 de la VT **de ce
  document**, ProtocolDefinition)``.

Le contrat fixe les noms des types et les champs d'empreinte du corpus
(``DocumentRef.image_sha256``, ``GroundTruthRef.content_sha256``,
``RunManifest.corpus``) ; il ne dit pas où le ``RunResult`` publie l'identité du
protocole, du corpus et de chaque observation. La **forme attendue** (``publie``,
``identifiants_d_observation`` de ``_identite``) : ``RunManifest.protocol``,
``.protocol_environment``, ``.corpus_identity`` et ``MetricScore.observation_id``.
Les valeurs ne se comparent que par égalité : ``H`` n'est pas fixée.

Origine : ``k4_observation_id_depend_du_corpus.py``, ``k4_protocole_depend_de_la_
plateforme.py``, ``r2_p11_definition_chargee.py``, ``r3_n4_n5_rejeu.py``
(ré-écrits : ces scripts ne rejouaient que des formules).
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import unicodedata
from pathlib import Path
from typing import Any

import pytest

from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.pipeline import PipelineSpec
from cinoc.domain.run_spec import RunSpec
from tests.adversarial.applicabilite_echecs._kit import corpus, step
from tests.adversarial.identite._identite import (
    Brique,
    Scenario,
    canon,
    copie_de_cinoc,
    ecrire_paquet,
    exiger,
    identifiants_d_observation,
    lancer,
    modifier,
    publie,
    texte,
)

pytestmark = pytest.mark.tranche("3")

T_RAW = "raw_text"


def _executer(
    dossier: Path,
    *,
    verites: dict[str, str] | None = None,
    sortie: str = "texte",
    profil: str | None = "nfc",
    metriques: tuple[str, ...] = ("cer",),
    documents: tuple[str, ...] = ("d1", "d2"),
    octets: dict[str, bytes] | None = None,
) -> dict[str, Any]:
    """Un run en mémoire : un document par entrée, une brique qui rend ``sortie``.
    ``octets`` remplace, après leur écriture, des fichiers du corpus (``d2.png``)."""
    verites = verites or {}
    references = {d: verites.get(d, "texte") for d in documents}
    brique = Brique("ce_a", texte(sortie))
    from cinoc.domain.artifacts import ArtifactType

    vue = EvaluationView(
        name="texte",
        candidate_types=frozenset({ArtifactType.RAW_TEXT}),
        metric_names=metriques,
        normalization_profile=profil,
    )
    spec = RunSpec(
        run_id="ce-protocole",
        corpus=corpus(dossier, references),
        pipelines=(
            PipelineSpec(
                name="p",
                initial_inputs=(ArtifactType.IMAGE,),
                steps=(step("a", "ce_a"),),
            ),
        ),
        evaluation=EvaluationSpec(views=(vue,)),
    )
    for nom, contenu in (octets or {}).items():
        (dossier / nom).write_bytes(contenu)
    return json.loads(lancer(spec, [brique]).model_dump_json())  # type: ignore[no-any-return]


# --------------------------------------------------------------------------
# Les noms que le contrat fixe, dans la couche qu'il fixe
# --------------------------------------------------------------------------

NOMS = [
    pytest.param("StepEnvironment", "pipeline", id="StepEnvironment-pipeline"),
    pytest.param(
        "ProtocolDefinition", "evaluation", id="ProtocolDefinition-evaluation"
    ),
    pytest.param("ProtocolEnvironment", None, id="ProtocolEnvironment"),
    pytest.param("CorpusIdentity", None, id="CorpusIdentity"),
    pytest.param("ObservationId", None, id="ObservationId"),
]


@pytest.mark.parametrize(("nom", "couche"), NOMS)
def test_noms__le_type_d_identite_existe_dans_sa_couche(
    nom: str, couche: str | None
) -> None:
    """§ 2.3 e, tableau « Couche » : ``StepDefinition``/``StepEnvironment`` en
    ``pipeline`` (4), ``ProtocolDefinition`` en ``evaluation`` (3) ; les autres
    types d'identité sont nommés par le contrat sans couche."""
    exiger(nom, couche, "§ 2.3 c-e")


def test_noms__les_empreintes_du_corpus_sont_des_champs_de_domain() -> None:
    """§ 2.3 e : ``GroundTruthRef.content_sha256`` et ``DocumentRef.image_sha256``
    — couche 1 (« empreintes en ``domain`` »)."""
    assert "content_sha256" in GroundTruthRef.model_fields, (
        "GroundTruthRef n'a pas de champ content_sha256"
    )
    assert "image_sha256" in DocumentRef.model_fields, (
        "DocumentRef n'a pas de champ image_sha256"
    )


# --------------------------------------------------------------------------
# I2 · l'identité du corpus
# --------------------------------------------------------------------------


def test_corpus__le_manifeste_porte_les_empreintes_des_octets(tmp_path: Path) -> None:
    """§ 2.3 e, I2 : ``RunManifest.corpus`` est un ``CorpusSpec`` **avec empreintes**.
    Chaque ``image_sha256`` et chaque ``content_sha256`` est le sha256 des octets du
    fichier, calculé ici par ``hashlib`` (``test_identite_image``/``test_identite_gt``
    de la contre-expertise : « l'image évaluée n'est pas vérifiable »)."""
    resultat = _executer(tmp_path)
    manifeste_corpus = publie(resultat, "corpus", "§ 2.3 e : RunManifest.corpus")
    documents = {d["id"]: d for d in manifeste_corpus["documents"]}
    assert set(documents) == {"d1", "d2"}
    for identifiant, document in documents.items():
        image = hashlib.sha256(
            (tmp_path / f"{identifiant}.png").read_bytes()
        ).hexdigest()
        verite = hashlib.sha256(
            (tmp_path / f"{identifiant}.gt.txt").read_bytes()
        ).hexdigest()
        assert document.get("image_sha256") == image, (identifiant, document)
        (gt,) = document["ground_truths"]
        assert gt.get("content_sha256") == verite, (identifiant, gt)


@pytest.mark.parametrize("quoi", ["image", "verite"])
def test_corpus__un_octet_change_l_identite_du_corpus(
    tmp_path: Path, quoi: str
) -> None:
    """I2 : un octet changé d'une image **ou** d'une vérité terrain change
    ``CorpusIdentity`` ; relancée sans rien changer, elle est égale à elle-même."""
    base = publie(_executer(tmp_path), "corpus_identity", "§ 2.3 d : CorpusIdentity")
    assert publie(_executer(tmp_path), "corpus_identity", "§ 2.3 d") == base
    nom = "d2.png" if quoi == "image" else "d2.gt.txt"
    octets = (tmp_path / nom).read_bytes()
    modifies = octets[:-1] + bytes([octets[-1] ^ 1])  # un seul bit d'un seul octet
    changee = _executer(tmp_path, octets={nom: modifies})
    assert publie(changee, "corpus_identity", "§ 2.3 d") != base, (
        f"un octet changé d'une {quoi} ne change pas CorpusIdentity"
    )


# --------------------------------------------------------------------------
# I3 · l'identité d'une observation ne dépend pas des autres documents
# --------------------------------------------------------------------------


def test_observation_id__corriger_la_verite_de_d2_ne_change_pas_celle_de_d1(
    tmp_path: Path,
) -> None:
    """I3 (``k4_observation_id_depend_du_corpus``) : corriger une coquille dans la
    vérité terrain de ``d2`` ne change ni l'``ObservationId`` de ``d1`` ni la
    ``ProtocolDefinition`` ; celui de ``d2`` change. Re-noter ``d1`` **seul** rend le
    même identifiant que dans le corpus entier."""
    avant = _executer(tmp_path)
    apres = _executer(tmp_path, verites={"d2": "texte corrigé"})
    seul = _executer(tmp_path, documents=("d1",))
    ids_avant = identifiants_d_observation(avant)
    ids_apres = identifiants_d_observation(apres)
    ids_seul = identifiants_d_observation(seul)
    assert ids_avant[("d1", "texte", "cer")] == ids_apres[("d1", "texte", "cer")], (
        "corriger la VT de d2 a changé l'ObservationId de d1"
    )
    assert ids_avant[("d2", "texte", "cer")] != ids_apres[("d2", "texte", "cer")]
    assert ids_seul[("d1", "texte", "cer")] == ids_avant[("d1", "texte", "cer")], (
        "re-noter d1 seul ne reproduit pas son identité"
    )
    assert publie(avant, "protocol", "§ 2.3 d") == publie(
        apres, "protocol", "§ 2.3 d"
    ), "la ProtocolDefinition dépend du corpus : elle contient encore ses empreintes"


def test_observation_id__depend_de_la_sortie_et_de_la_verite_de_son_document(
    tmp_path: Path,
) -> None:
    """§ 2.3 d : ``ObservationId = H(sortie notée, VT de ce document, protocole)`` —
    changer **l'un** des trois change l'identifiant : la sortie, la vérité terrain de
    ce document, le protocole (ici le profil de normalisation)."""
    base = identifiants_d_observation(_executer(tmp_path))[("d1", "texte", "cer")]
    autre_sortie = identifiants_d_observation(_executer(tmp_path, sortie="autre"))
    autre_verite = identifiants_d_observation(
        _executer(tmp_path, verites={"d1": "une autre vérité"})
    )
    autre_profil = identifiants_d_observation(_executer(tmp_path, profil="caseless"))
    assert autre_sortie[("d1", "texte", "cer")] != base
    assert autre_verite[("d1", "texte", "cer")] != base
    assert autre_profil[("d1", "texte", "cer")] != base


# --------------------------------------------------------------------------
# I3, I5 · la définition du protocole
# --------------------------------------------------------------------------


def test_protocole__profil_metrique_et_unicode_changent_la_definition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """I3 : « changer de profil, de métrique ou de version Unicode change la
    définition » du protocole. Quatre runs, quatre définitions deux à deux
    différentes."""
    base = publie(_executer(tmp_path), "protocol", "§ 2.3 d : ProtocolDefinition")
    profil = publie(_executer(tmp_path, profil="caseless"), "protocol", "§ 2.3 d")
    metrique = publie(_executer(tmp_path, metriques=("wer",)), "protocol", "§ 2.3 d")
    monkeypatch.setattr(unicodedata, "unidata_version", "99.0.0")
    unicode_ = publie(_executer(tmp_path), "protocol", "§ 2.3 d")
    definitions = [canon(v) for v in (base, profil, metrique, unicode_)]
    assert len(set(definitions)) == 4, (
        "profil, métrique et version Unicode ne changent pas tous la définition du "
        "protocole : " + str([d[:40] for d in definitions])
    )


def test_protocole__l_environnement_porte_extensions_versions_et_plateforme(
    tmp_path: Path,
) -> None:
    """§ 2.3 d : ``ProtocolEnvironment`` = extensions compilées chargées (rapidfuzz,
    numpy, scipy…), leurs versions, plateforme — publié **à part** de la définition."""
    resultat = _executer(tmp_path)
    environnement = canon(
        publie(resultat, "protocol_environment", "§ 2.3 d : ProtocolEnvironment")
    ).lower()
    for distribution in ("rapidfuzz", "numpy", "scipy"):
        version = importlib.metadata.version(distribution)
        assert distribution in environnement and version in environnement, (
            f"{distribution} {version} n'est pas dans l'environnement du protocole"
        )
    assert platform.system().lower() in environnement
    definition = canon(publie(resultat, "protocol", "§ 2.3 d")).lower()
    assert importlib.metadata.version("numpy") not in definition, (
        "la définition portable du protocole contient une version d'extension"
    )


@pytest.mark.parametrize(
    ("fichier", "change"),
    [
        pytest.param("domain/corpus.py", True, id="domain"),
        pytest.param("formats/text/normalization.py", True, id="formats-profils"),
        pytest.param("evaluation/metrics/text.py", True, id="evaluation-metrique"),
        pytest.param("reports/__init__.py", False, id="reports-hors-protocole"),
        pytest.param(
            "adapters/ocr/precomputed.py", False, id="adapters-hors-protocole"
        ),
    ],
)
def test_protocole__sources_sur_disque_de_domain_formats_et_evaluation(
    tmp_path: Path, fichier: str, change: bool
) -> None:
    """I3 : la définition « hache les sources **sur disque** » de ``cinoc.domain``,
    ``cinoc.formats`` et ``cinoc.evaluation`` (et des profils). Une copie des sources,
    placée avant l'installation, donne la même définition que l'original (elle ne
    dépend pas de l'emplacement) ; un commentaire dans un de ces fichiers la change ;
    un fichier de ``reports`` ou d'``adapters`` — hors de ces trois paquets — ne la
    change pas."""
    scenario = Scenario(tmp_path / "s")
    ecrire_paquet(scenario.paquets)

    def definition(cache: str, copie: Path | None) -> str:
        execution = scenario.lancer(cache=tmp_path / cache, pythonpath=copie)
        return canon(
            publie(execution.resultat, "protocol", "§ 2.3 d : ProtocolDefinition")
        )

    original = definition("c0", None)
    copie = copie_de_cinoc(tmp_path / "copie")
    assert definition("c1", copie) == original, (
        "les mêmes sources, ailleurs sur le disque, donnent une autre définition"
    )
    modifier(copie / "cinoc" / fichier)
    modifiee = definition("c2", copie)
    assert (modifiee != original) is change, (
        f"modifier cinoc/{fichier} {'ne change pas' if change else 'change'} la "
        "définition du protocole"
    )


def test_protocole__identique_pour_des_processus_aux_modules_charges_differents(
    tmp_path: Path,
) -> None:
    """I3, ``r2_p11_definition_chargee`` : trois processus qui calculent le même CER
    en chargeant des ensembles de modules différents (68 ou 69 modules dans le
    script d'origine) ont la **même** ``ProtocolDefinition`` — et elle suit pourtant
    les sources (test précédent : l'égalité n'est pas un vide)."""
    scenario = Scenario(tmp_path)
    ecrire_paquet(scenario.paquets)
    definitions = [
        canon(
            publie(
                scenario.lancer(cache=tmp_path / f"c{i}", precharge=precharge).resultat,
                "protocol",
                "§ 2.3 d",
            )
        )
        for i, precharge in enumerate(
            [
                [],
                ["cinoc.formats.images"],
                ["cinoc.evaluation.longitudinal", "scipy.stats"],
            ]
        )
    ]
    assert len(set(definitions)) == 1, (
        "la définition du protocole dépend de ce que le processus a chargé"
    )
