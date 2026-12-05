"""Définition et empreinte d'une étape : **une seule** fonction pour la provenance
et la reprise.

Ce qui détermine la sortie d'une étape, et rien d'autre :

- l'**étape** elle-même (``PipelineStep`` : brique, ``params``, types, câblage) ;
- l'**identité du module** qui l'exécute (:class:`ModuleIdentity`) : sa version
  déclarée et ses **réglages effectifs** — saisis, défauts compris, et toute
  configuration lue dans l'environnement qui change la cible (un endpoint, le
  modèle demandé) ; **pas** ses réglages d'exploitation (un délai, le nom de la
  variable d'une clé, « auto-hébergé »), que la brique déclare
  ``affects_output=False`` (``pipeline.params``) : ils vont au manifeste, et les
  changer ne fait réexécuter aucune inférence ;
- :data:`EXECUTION_VERSION`, pour ce que l'exécuteur ajoute hors des modules, et
  :data:`FANOUT_VERSION` pour ce qu'en fait le fan-out (découpe des régions,
  lignes), dans l'empreinte des seules étapes ``fanout``.

Cet ensemble est la **partie déclarée** de la définition de l'étape
(:class:`StepDefinition`), celle que le ``StepRecord`` porte. La version **du
paquet** n'y entre pas : une correction de métrique ne change aucune sortie
d'inférence, et la mettre dans l'empreinte faisait re-payer toute une campagne à
chaque montée de version. Ce qu'elle remplace, c'est l'engagement de chaque module
à relever sa ``version`` quand sa sortie peut changer.

La définition porte aussi une **partie calculée** (:class:`ComputedDefinition`,
K4, ``CONTRATS.md`` § 2.3 c) : les sources sur disque de la brique et de sa
fermeture statique d'imports, ses fichiers de poids, les distributions tierces
qu'elle atteint, la sortie complète de ``--version`` de ses binaires. Elle **n'entre
ni dans l'empreinte ni dans la clé** : elle se **valide** quand on veut réutiliser
un record. La clé dit « c'est la même question » ; la validation dit « le même code
la répondrait ». À côté, :class:`StepEnvironment` est l'instantané du processus à
la fin de l'étape : il valide aussi, et ne fait jamais partie de l'identité.

``ProvenanceRecord.parameters_hash`` **est** l'empreinte de la partie déclarée
(estampillée par l'exécuteur). La clé de recherche d'un record
(:func:`lookup_key`) la complète de ce que l'étape **consomme** : le document,
le ``(type, content_hash)`` de chaque artefact lu, le contenu des fichiers que
le module déclare lire (``unit_inputs``) et l'identifiant de répétition ; l'image
du document y entre par son empreinte déclarée, jamais relue sur le disque. Elle
ne contient rien de ce qui n'est connu qu'**après** l'exécution, ni la version du
paquet, ni l'identifiant du run, ni un binaire.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from cinoc.domain.artifacts import Artifact, ArtifactType, compute_content_hash
from cinoc.domain.errors import ArtifactIntegrityError
from cinoc.domain.layout import LayoutTextLevel
from cinoc.domain.pipeline import PipelineStep

#: Version de ce que l'**exécuteur** fait d'une étape, hors du module : la
#: résolution des entrées (le fan-out a la sienne, ci-dessous). À relever quand ce
#: code peut changer une sortie — comme un module relève la sienne. (La version du
#: paquet n'est pas ce signal : elle change à chaque commit, métriques comprises.)
EXECUTION_VERSION = "1"

#: Version de ce que le **fan-out** fait des sorties d'un reconnaisseur par
#: région (découpe en lignes, greffe d'un sous-layout) — hachée dans l'empreinte
#: des seules étapes ``fanout`` : la relever ré-exécute ce qui passe par le
#: fan-out, pas un OCR ou un VLM de page entière. **2** : un texte de région
#: rendu sans layout devient une ligne par ligne de texte, plus une seule ligne
#: qui contenait des sauts de ligne (D-311). **3** : une ligne de sous-layout à
#: séparateurs est scindée en une ligne par partie (``<id>.<k>``), comme la branche
#: texte (tranche 4, § 2.4 d).
FANOUT_VERSION = "3"

#: Version du fan-out **par ligne** (``fanout_unit: line``, D-321) : à incrémenter
#: quand la regreffe change de sens (découpe, texte gardé, lignes perdues).
LINE_FANOUT_VERSION = "1"


class ComputedDefinition(BaseModel):
    """La partie **calculée** d'une définition d'étape : ce que le processus
    courant lit sur le disque (jamais ce qu'il a chargé).

    ``sources`` : empreinte des ``.py`` de la fermeture statique de la brique
    (``None`` : sources introuvables) ; ``files`` : le détail, un chemin relatif
    et un SHA-256 par fichier ; ``weights`` : ``{nom : sha256}`` des fichiers de
    poids ; ``distributions`` : ``{distribution tierce atteinte : version}`` ;
    ``binaries`` : ``{nom : sortie complète de --version}`` (``absent`` si le
    binaire n'est pas dans le ``PATH``) ; ``facts`` : ce que le module déclare
    savoir avant l'appel (le digest d'un modèle servi par un serveur local, la
    version d'un modèle de langue) ; ``labels`` : les limites écrites
    (``resolution_statique``, ``poids_non_declares``).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    sources: str | None = None
    files: dict[str, str] = Field(default_factory=dict)
    weights: dict[str, str] = Field(default_factory=dict)
    distributions: dict[str, str] = Field(default_factory=dict)
    binaries: dict[str, str] = Field(default_factory=dict)
    facts: dict[str, str] = Field(default_factory=dict)
    labels: tuple[str, ...] = ()
    #: ``preserves_region_ids`` que le module **déclare** (§ 2.4 a) : une propriété de
    #: son code lue à chaque run, **validée** avec le reste — un record produit sous
    #: une autre déclaration ne se relit pas — et que le record porte (aucun module
    #: n'est construit pour relire une archive). Hors de l'empreinte et de la clé.
    preserves_region_ids: bool = False
    #: ``layout_text_level`` que le module **déclare** : le niveau texte de sa sortie
    #: ``LAYOUT`` (``absent`` : un segmenteur ; ``present``, défaut ; ``inherited`` :
    #: celui de son entrée). Même régime que la précédente : lue à chaque run,
    #: validée, portée par le record, hors de l'empreinte et de la clé.
    layout_text_level: LayoutTextLevel = "present"


class BinaryEnvironment(BaseModel):
    """Un binaire **résolu par son nom** : son chemin d'aujourd'hui, l'empreinte
    de l'exécutable et celle des bibliothèques qu'il charge (``ld.so --list``,
    ``otool -L``). ``path`` vaut ``None`` quand le nom n'est pas dans le ``PATH``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    path: str | None = None
    sha256: str | None = None
    libraries: dict[str, str] = Field(default_factory=dict)


class StepEnvironment(BaseModel):
    """L'instantané du **processus** à la fin d'une étape (R9, R10).

    Une **sur-approximation** : il contient aussi ce que d'autres étapes ont
    chargé, donc ne dépend ni de l'ordre des étapes ni de celui des documents.
    ``modules`` : ``{nom : sha256}`` de chaque fichier de module hors bibliothèque
    standard présent dans ``sys.modules`` (``.py``, ``.so``, ``.pyd``) ;
    ``libraries`` : ``{chemin : sha256}`` de chaque bibliothèque partagée mappée ;
    ``binaries`` : ceux que la brique déclare lancer ; plateforme, implémentation
    et version de l'interpréteur. ``completeness`` dit ``partiel`` là où le système
    ne permet pas de lister les bibliothèques mappées : la limite est écrite.
    Il sert à **valider** un record, et à qualifier une reproduction — jamais à
    l'identifier.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    system: str = ""
    machine: str = ""
    implementation: str = ""
    python: str = ""
    completeness: Literal["complet", "partiel"] = "complet"
    modules: dict[str, str] = Field(default_factory=dict)
    libraries: dict[str, str] = Field(default_factory=dict)
    binaries: dict[str, BinaryEnvironment] = Field(default_factory=dict)


@dataclass(frozen=True)
class ModuleIdentity:
    """Ce qui, d'un module construit, détermine ses sorties.

    ``settings`` : réglages **effectifs**, sans valeur secrète (une clé tournée ne
    change aucune sortie, et l'empreinte voyage dans le nom d'un dossier
    d'archive). ``operational`` : réglages d'exploitation saisis — écrits au
    manifeste avec ``settings``, **jamais** hachés. ``computed`` : la partie
    calculée de la définition (sources, poids, binaires), lue sur le disque au
    début du run ; elle ne se hache pas non plus, elle se valide.
    """

    version: str
    settings: Mapping[str, object] = field(default_factory=dict)
    operational: Mapping[str, object] = field(default_factory=dict)
    computed: ComputedDefinition = field(default_factory=ComputedDefinition)


def canonical_json(payload: object) -> bytes:
    """JSON déterministe (clés triées, UTF-8) — la forme qu'on hache."""
    return json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")


class StepDefinition(BaseModel):
    """La **définition** d'une étape : sa partie déclarée — la brique et son
    câblage (``step``), la version déclarée du module, ses réglages **envoyés**
    (modèle demandé compris) — et sa partie calculée (``computed``).

    Immuable ; elle voyage dans le ``StepRecord``. Seule la partie déclarée
    s'empreinte (:attr:`fingerprint`) et entre dans la clé : la partie calculée se
    **valide** (``CONTRATS.md`` § 2.2, deux temps).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    step: PipelineStep
    version: str
    settings: dict[str, Any] = Field(default_factory=dict)
    computed: ComputedDefinition = Field(default_factory=ComputedDefinition)
    @property
    def preserves_region_ids(self) -> bool:
        """Le module déclare conserver les identifiants de région et leur géométrie
        (lu par la vérification de filiation d'une mise en page, § 2.4 a)."""
        return self.computed.preserves_region_ids

    @property
    def layout_text_level(self) -> LayoutTextLevel:
        """Le niveau texte que le module déclare pour sa mise en page."""
        return self.computed.layout_text_level

    @classmethod
    def of(cls, step: PipelineStep, identity: ModuleIdentity) -> StepDefinition:
        return cls(
            step=step,
            version=identity.version,
            settings=dict(identity.settings),
            computed=identity.computed,
        )

    @property
    def fingerprint(self) -> str:
        """Empreinte SHA-256 de la partie **déclarée** (= ``parameters_hash``)."""
        payload: dict[str, Any] = {
            "execution": EXECUTION_VERSION,
            "step": self.step.model_dump(mode="json"),
            "module": {"version": self.version, "settings": self.settings},
        }
        if self.step.fanout:
            payload["fanout"] = (
                f"line-{LINE_FANOUT_VERSION}"
                if self.step.fanout_unit == "line"
                else FANOUT_VERSION
            )
        return compute_content_hash(canonical_json(payload))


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
    "FANOUT_VERSION",
    "BinaryEnvironment",
    "ComputedDefinition",
    "ModuleIdentity",
    "StepDefinition",
    "StepEnvironment",
    "canonical_json",
    "lookup_key",
    "step_fingerprint",
    "verify_integrity",
]
