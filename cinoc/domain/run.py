"""``RunManifest`` — empreinte immuable d'un run de benchmark.

Source de vérité d'un run : quoi (corpus + pipelines + vues), avec quelle
version du code, quand, et avec quelles dépendances. Sérialisé en
``run_manifest.json`` ; combiné aux JSONL de résultats, il permet de
reconstituer un run sans objets Python live.

Garantie de reproductibilité : à ``pipeline_specs`` + ``adapter_kwargs``
(réglages effectifs) + ``module_versions`` + ``system_binaries_lock``
identiques, ré-exécuter donne les mêmes sorties (au déterminisme près des
moteurs externes, et au modèle servi près — le record de chaque étape dit lequel) ;
à ``code_version`` + ``dependencies_lock`` + ``unicode_version`` identiques en
plus, les mêmes métriques.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.evaluation import EvaluationView, FailurePolicy
from cinoc.domain.identity import CorpusIdentity
from cinoc.domain.pipeline import PipelineSpec


class ModifiedFile(BaseModel):
    """Un fichier dont l'empreinte a changé **pendant** le run (voir
    ``RunManifest.modified_during_run``) : son **nom** — jamais un chemin absolu — et
    les deux empreintes.

    ``kind`` dit ce que ``name`` désigne : un ``module`` (nom pointé), une
    ``library`` partagée, un ``binary`` (le nom que la brique déclare lancer) ou un
    fichier de ``weight`` (nom relatif à sa racine déclarée)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["module", "library", "binary", "weight"]
    name: str = Field(min_length=1, max_length=512)
    sha256_before: str = Field(pattern=r"^[0-9a-f]{64}$")
    #: ``None`` : le fichier a disparu ou ne se lit plus.
    sha256_after: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class RunManifest(BaseModel):
    """Empreinte immuable d'un run de benchmark.

    ``started_at`` / ``completed_at`` capturent le wall-clock du run mais
    n'entrent pas dans les comparaisons de reproductibilité.

    Attributs
    ---------
    run_id:
        Identifiant unique, filesystem-safe.
    corpus_name / n_documents:
        Corpus traité.
    pipeline_specs:
        Specs complètes des pipelines (steps, params, inputs_from…),
        incluses intégralement pour reproductibilité.
    adapter_kwargs:
        ``{adapter_name: réglages effectifs}`` — les kwargs saisis complétés de
        ce que le module déclare appliquer (``effective_settings()`` : modèle
        demandé, prompt, défauts, endpoint lu dans l'environnement). C'est
        exactement ce que hache l'empreinte de l'étape. Les valeurs secrètes
        n'y figurent pas (``<secret>``).
    view_specs:
        Vues d'évaluation appliquées.
    failure_policy:
        Ce qu'une unité en échec devient dans les agrégats (``exclude`` :
        hors de la moyenne ; ``empty_page`` : notée comme une page vide). Un
        agrégat ne se relit pas sans elle.
    code_version:
        Version du code.
    dependencies_lock / system_binaries_lock:
        Snapshots ``{distribution: version}`` (``cinoc`` et ses dépendances
        installées, SDK des moteurs compris) et ``{binaire: version}`` (ceux
        que les modules du run enveloppent ; ceux de l'archive pour un run
        ``--offline``, qui n'exécute rien) — indispensables à la
        reproductibilité.
    unicode_version:
        Version de la base Unicode de l'interpréteur
        (``unicodedata.unidata_version``) : la normalisation NFC/NFD, la
        casse et les catégories de caractères en dépendent, donc les métriques.
    corpus / corpus_identity:
        Le corpus **tel qu'il a été lu** : une ``CorpusSpec`` dont chaque image et
        chaque vérité terrain porte l'empreinte SHA-256 de ses octets
        (``image_sha256``, ``content_sha256``), et ``CorpusIdentity`` qui les
        résume. Les chemins locaux y sont portables (relatifs à la racine de la
        spec) ou, hors racine, remplacés par l'adresse du contenu
        (``sha256:<empreinte>``) : un ``RunResult`` ne porte jamais un chemin
        absolu de la machine qui l'a produit.
    protocol / protocol_environment:
        ``ProtocolDefinition`` (portable : spec des vues, métriques, profils,
        version Unicode, sources de ``domain``/``formats``/``evaluation``) et
        ``ProtocolEnvironment`` (extensions compilées de la fermeture du
        protocole, leurs versions, plateforme) **sous la forme publiée**
        (``digest`` + contenu) : ces types
        sont de la couche ``evaluation``, que la couche 1 ne peut pas nommer.
        Deux runs de même ``protocol`` donnent mêmes statistiques et scalaires,
        quel que soit l'environnement ; l'écart d'environnement est publié, pas
        caché.
    derived_from:
        Empreinte racine de l'**archive** dont ce résultat dérive (réévaluation,
        reproduction) ; ``None`` pour un run qui n'en dérive pas.
    archive_verdict:
        Ce que la lecture de l'archive dont ce résultat dérive a conclu :
        ``integrity_only`` (aucune ancre fournie : l'intégrité seule est vérifiée) ou
        ``authenticated`` (l'ancre fournie égale l'empreinte racine) ; ``None`` sans
        ``derived_from``. Le rapport l'affiche à côté de ``derived_from``.
    environment_sha256:
        L'empreinte du **blob** qui porte l'union des environnements des étapes du run
        (``environments/<sha256>.json`` dans le cache, ``data/environment.json`` dans
        une archive) : le manifeste en publie l'empreinte, pas le contenu. ``None``
        sans cache (aucun environnement n'est lu).
    modified_during_run:
        Les fichiers dont l'empreinte a été **mémoïsée** pendant ce run (sources de
        la fermeture des briques, modules chargés) et qu'on a trouvés **modifiés** à
        sa fin (taille, ``mtime_ns`` ou inode changés, puis contenu différent au
        re-hachage). Les records écrits portent l'empreinte lue au début : la
        prochaine validation les refuse, et le cache se répare de lui-même. Vide :
        rien n'a bougé. Chaque entrée porte le **nom** du module, de la
        bibliothèque, du binaire ou du fichier de poids (relatif à sa racine
        déclarée) et les deux empreintes : jamais un chemin absolu, le résultat
        reste portable. Limite publiée : une écriture qui garde taille, date et
        inode échappe à ce contrôle.
    module_versions:
        ``{adapter_name: module.version}`` — version déclarée de chaque
        module exécuté (R-2). La version *binaire* d'un moteur externe
        (tesseract…) relève de ``system_binaries_lock`` (capture live).

    Le modèle **servi** n'est pas au manifeste : un alias change de cible sans
    prévenir, entre deux unités comme entre deux runs, et une union par run
    attribuerait à une unité le modèle d'une autre. Il est publié par étape et
    par unité (``StepRecord.served_models`` ; les lignes d'exécution du
    ``RunResult``), à côté du modèle **demandé** (``adapter_kwargs``).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str = Field(min_length=1, max_length=256)
    corpus_name: str = Field(min_length=1, max_length=128)
    n_documents: int = Field(ge=0)
    pipeline_specs: tuple[PipelineSpec, ...] = Field(default_factory=tuple)
    adapter_kwargs: dict[str, dict[str, Any]] = Field(default_factory=dict)
    view_specs: tuple[EvaluationView, ...] = Field(default_factory=tuple)
    failure_policy: FailurePolicy = "exclude"
    code_version: str = Field(min_length=1, max_length=128)
    started_at: datetime
    completed_at: datetime
    dependencies_lock: dict[str, str] = Field(default_factory=dict)
    system_binaries_lock: dict[str, str] = Field(default_factory=dict)
    unicode_version: str | None = Field(default=None, max_length=32)
    module_versions: dict[str, str] = Field(default_factory=dict)
    metadata: dict[str, str] = Field(default_factory=dict)
    corpus: CorpusSpec | None = None
    corpus_identity: CorpusIdentity | None = None
    protocol: dict[str, Any] | None = None
    protocol_environment: dict[str, Any] | None = None
    derived_from: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    archive_verdict: Literal["integrity_only", "authenticated"] | None = None
    environment_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    modified_during_run: tuple[ModifiedFile, ...] = ()

    @property
    def duration_seconds(self) -> float:
        """Durée wall-clock du run en secondes."""
        return (self.completed_at - self.started_at).total_seconds()


def utcnow() -> datetime:
    """Timestamp UTC (utile pour les fixtures)."""
    return datetime.now(tz=UTC)


__all__ = ["ModifiedFile", "RunManifest", "utcnow"]
