"""Définition et empreinte d'une étape : **une seule** fonction pour la provenance
et la reprise.

Ce qui détermine la sortie d'une étape, et rien d'autre :

- l'**étape** elle-même (``PipelineStep`` : brique, ``params``, types, câblage) ;
- l'**identité du module** qui l'exécute (:class:`ModuleIdentity`) : sa version
  déclarée, ses **réglages effectifs** — saisis, défauts compris, et toute
  configuration lue dans l'environnement qui change la cible (un endpoint, le
  modèle demandé) — et les **binaires système** qu'il enveloppe (tesseract) ;
  **pas** ses réglages d'exploitation (un délai, le nom de la variable d'une
  clé, « auto-hébergé »), que la brique déclare ``affects_output=False``
  (``pipeline.params``) : ils vont au manifeste, et les changer ne fait
  réexécuter aucune inférence ;
- :data:`EXECUTION_VERSION`, pour ce que l'exécuteur ajoute hors des modules
  (fan-out, découpe des régions).

Cet ensemble est la **définition déclarée** de l'étape (:class:`StepDefinition`),
celle que le ``StepRecord`` porte. La version **du paquet** n'y entre pas : une
correction de métrique ne change aucune sortie d'inférence, et la mettre dans
l'empreinte faisait re-payer toute une campagne à chaque montée de version. Ce
qu'elle remplace, c'est l'engagement de chaque module à relever sa ``version``
quand sa sortie peut changer. (Les sources sur disque de la brique et son
environnement, eux, relèvent de la **validation** d'un record — tranche 3.)

``ProvenanceRecord.parameters_hash`` **est** l'empreinte de la définition
(estampillée par l'exécuteur). La clé de recherche d'un record
(:func:`lookup_key`) la complète de ce que l'étape **consomme** : le document,
le ``(type, content_hash)`` de chaque artefact lu, le contenu des fichiers que
le module déclare lire (``unit_inputs``, dont l'image) et l'identifiant de
répétition. Elle ne contient rien de ce qui n'est connu qu'**après**
l'exécution, ni la version du paquet, ni l'identifiant du run.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from cinoc.domain.artifacts import Artifact, ArtifactType, compute_content_hash
from cinoc.domain.errors import ArtifactIntegrityError
from cinoc.domain.pipeline import PipelineStep

#: Version de ce que l'**exécuteur** fait d'une étape, hors du module : le
#: fan-out par région, la découpe des blocs, la résolution des entrées. À
#: relever quand ce code peut changer une sortie — comme un module relève la
#: sienne. (La version du paquet n'est pas ce signal : elle change à chaque
#: commit, métriques comprises.)
EXECUTION_VERSION = "1"


@dataclass(frozen=True)
class ModuleIdentity:
    """Ce qui, d'un module construit, détermine ses sorties.

    ``settings`` : réglages **effectifs**, sans valeur secrète (une clé tournée ne
    change aucune sortie, et l'empreinte voyage dans le nom d'un dossier
    d'archive). ``binaries`` : versions des binaires externes enveloppés.
    ``operational`` : réglages d'exploitation saisis — écrits au manifeste avec
    ``settings``, **jamais** hachés.
    """

    version: str
    settings: Mapping[str, object] = field(default_factory=dict)
    binaries: Mapping[str, str] = field(default_factory=dict)
    operational: Mapping[str, object] = field(default_factory=dict)


def canonical_json(payload: object) -> bytes:
    """JSON déterministe (clés triées, UTF-8) — la forme qu'on hache."""
    return json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")


class StepDefinition(BaseModel):
    """La **définition déclarée** d'une étape : ce qui, avant d'exécuter, décide
    de sa sortie — la brique et son câblage (``step``), la version déclarée du
    module, ses réglages **envoyés** (modèle demandé compris) et les binaires
    qu'il enveloppe. Immuable ; elle voyage dans le ``StepRecord``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    step: PipelineStep
    version: str
    settings: dict[str, Any] = Field(default_factory=dict)
    binaries: dict[str, str] = Field(default_factory=dict)

    @classmethod
    def of(cls, step: PipelineStep, identity: ModuleIdentity) -> StepDefinition:
        return cls(
            step=step,
            version=identity.version,
            settings=dict(identity.settings),
            binaries=dict(identity.binaries),
        )

    @property
    def fingerprint(self) -> str:
        """Empreinte SHA-256 de la définition (= ``parameters_hash``)."""
        return compute_content_hash(
            canonical_json(
                {
                    "execution": EXECUTION_VERSION,
                    "step": self.step.model_dump(mode="json"),
                    "module": {
                        "version": self.version,
                        "settings": self.settings,
                        "binaries": self.binaries,
                    },
                }
            )
        )


def step_fingerprint(step: PipelineStep, identity: ModuleIdentity) -> str:
    """Empreinte SHA-256 de ``step`` exécutée par un module d'``identity``."""
    return StepDefinition.of(step, identity).fingerprint


def lookup_key(
    definition: StepDefinition,
    *,
    pipeline_name: str,
    document_id: str,
    consumed: Sequence[tuple[str, str]],
    unit_inputs: Sequence[tuple[str, str]],
    repetition_id: int,
) -> str:
    """Clé de recherche du record d'une étape (``lookup_key``, § 2.2).

    ``H(définition déclarée, pipeline, document, artefacts consommés, fichiers
    d'entrée déclarés, répétition)`` : le **nom du pipeline** est une entrée de
    l'étape (une brique le reçoit dans ``RunContext.pipeline_name``) et fait que
    deux pipelines ne partagent jamais un record, même à définition et entrées
    égales ; seuls les blobs, adressés par contenu, sont mutualisés.
    ``consumed`` est la liste des ``(type, content_hash)`` lus, **triée** ici ;
    ``unit_inputs`` celle des ``(nom, sha256)`` déclarés par le module, dans
    l'ordre où il les déclare.
    Seule la partie connue **avant** l'exécution y entre : la recherche trouve
    un record, la validation (tranche 3) décide s'il se réutilise.
    """
    return compute_content_hash(
        canonical_json(
            {
                "definition": definition.fingerprint,
                "pipeline": pipeline_name,
                "document": document_id,
                "consumed": sorted([t, h] for t, h in consumed),
                "unit_inputs": [[name, digest] for name, digest in unit_inputs],
                "repetition": repetition_id,
            }
        )
    )


def verify_integrity(outputs: Mapping[ArtifactType, Artifact]) -> None:
    """L'empreinte que le module déclare pour un fichier est celle de ses octets :
    sinon la clé des étapes aval, le blob archivé et le rapport citeraient un
    contenu que personne n'a lu. Vérifiée **par l'exécuteur**, avec ou sans cache :
    la même spec donne la même issue. ``ArtifactIntegrityError`` sinon."""
    for artifact in outputs.values():
        declared = artifact.content_hash
        if declared is None or artifact.uri is None or "://" in artifact.uri:
            continue
        path = Path(artifact.uri)
        if not path.is_file():
            continue
        actual = compute_content_hash(path.read_bytes())
        if actual != declared:
            raise ArtifactIntegrityError(
                f"artefact {artifact.id!r} : empreinte déclarée {declared[:12]}… ≠ "
                f"empreinte des octets écrits {actual[:12]}… — un module déclare "
                "l'empreinte des octets de son fichier (écrit en octets, sans "
                "traduction de fin de ligne)."
            )


__all__ = [
    "EXECUTION_VERSION",
    "ModuleIdentity",
    "StepDefinition",
    "canonical_json",
    "lookup_key",
    "step_fingerprint",
    "verify_integrity",
]
