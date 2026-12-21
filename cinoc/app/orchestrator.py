"""Orchestrateur de run (couche 6) — **coquille mince qui ne calcule pas**.

Câble les couches internes : construit les modules (registre), fait tourner
l'exécuteur (couche 4) par document, passe les artefacts au runner d'évaluation
(couche 3), assemble le ``RunResult`` + le ``RunManifest``. Il **n'évalue rien
lui-même** (l'assemblage métrique vit en ``evaluation``) et **n'exécute aucun
moteur** (les modules le font). Il ne reconstruit pas non plus un échec :
l'exécuteur le rend, dans le record de l'étape fautive.

Exécution **parallèle** des unités ``(pipeline × document)`` sur un pool de
threads borné (gros corpus) : chaque unité est indépendante (un dossier de
workspace par pipeline et par étape + fichiers nommés par ``document_id`` → aucune
collision). Chaque étape rend son record durable **avant** que la suivante ne
démarre (``app.resume``) : l'annulation arrête la file, et ce qui a été payé est
déjà archivé. Le **déterminisme** est garanti par construction : l'exécution est
concurrente, mais l'assemblage du ``RunResult`` se fait **dans l'ordre du spec**,
pas dans l'ordre d'achèvement → sortie byte-identique au séquentiel
(``max_workers=1``).
"""

from __future__ import annotations

import logging
import os
import re
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import Literal
from urllib.parse import urlsplit

from cinoc.adapters.corpus._http import CorpusHttpError, download
from cinoc.adapters.layout.crop import crop_region
from cinoc.app.archived_ledger import ArchivedLedger
from cinoc.app.corpus_hashes import hashed_corpus
from cinoc.app.error_shares import ErrorSharesCollector
from cinoc.app.ladder import expand_ladders
from cinoc.app.metric_registry import metric_registry_for
from cinoc.app.modules.registry import ModuleRegistry
from cinoc.app.portable_paths import (
    portable_corpus,
    portable_result,
    relativize_message,
)
from cinoc.app.resume import ResumeStore, RunMode
from cinoc.app.run_environment import run_environment
from cinoc.app.run_manifest import (
    SECRET_PLACEHOLDER,
    archived_identities,
    binaries_lock,
    build_manifest,
    module_identities,
    secret_values,
)
from cinoc.app.security import safe_stem
from cinoc.app.unit_ledger import RecordMissing, UnitLedger
from cinoc.app.usage_lines import MESSAGE_MAX, usage_line
from cinoc.domain.artifacts import Artifact, ArtifactType, StepArtifacts
from cinoc.domain.deadline import Deadline
from cinoc.domain.documents import DocumentRef
from cinoc.domain.errors import CinocError
from cinoc.domain.pipeline import INITIAL_STEP_ID, PipelineSpec
from cinoc.domain.run import RunManifest, utcnow
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.context import ScoredSink
from cinoc.evaluation.result import (
    DocumentUsage,
    RunResult,
)
from cinoc.evaluation.runner import evaluate_run
from cinoc.evaluation.scoring import unusable_ground_truths
from cinoc.evaluation.zone_reach import unlocatable_zones
from cinoc.pipeline.environment import IdentityProbe
from cinoc.pipeline.executor import PipelineExecutor
from cinoc.pipeline.protocols import Module
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import DocumentExecution, StepRecord

logger = logging.getLogger(__name__)


class OrchestrationError(CinocError):
    """Run impossible à exécuter (document sans image, etc.)."""


class ArchiveIncompleteError(OrchestrationError):
    """Relecture (``rescore``) : une étape nécessaire manque à l'archive.

    En ``rescore`` rien ne s'exécute : une étape absente — jamais produite, ou
    produite sous une autre clé (module relevé, binaire changé, réglage ou
    répétition différents) — fait échouer le run au lieu d'être exécutée en
    silence.
    """


#: Sorties d'un run, indexées ``pipeline → document → étape → type → artefact``
#: (``by_step`` de chaque unité, entrées initiales sous ``INITIAL_STEP_ID`` ; le
#: pool d'une unité se lit par ``latest_by_type``). Une unité en échec garde les
#: étapes de son amont et rien de l'étape fautive ni de son aval.
PipelineOutputs = Mapping[str, Mapping[str, StepArtifacts]]
#: Sink optionnel d'artefacts : reçoit les sorties **avant** le nettoyage du
#: workspace (les URI sont encore lisibles). La couche 6 (app) le fournit ;
#: l'orchestrateur l'invoque sans rien connaître de sa cible (un store, etc.).
ArtifactSink = Callable[[PipelineOutputs, RunManifest], None]


@dataclass(frozen=True)
class UnitProgress:
    """Une unité (concurrent × document) **terminée** : où en est le run, et ce
    qu'elle a donné. Le web en tire sa barre (SSE), la CLI une ligne (D-307)."""

    done: int
    total: int
    pipeline: str
    document_id: str
    #: ``ok`` / ``truncated`` / ``partial`` / ``failed`` (issue de l'unité), ou
    #: ``resumed`` : toutes ses étapes relues de l'archive, aucune exécutée.
    outcome: str


#: Callback de progression, émis après chaque unité (succès **ou** échec isolé).
ProgressCallback = Callable[[UnitProgress], None]


#: Variable d'environnement (ops) : nombre de threads d'exécution par défaut.
_WORKERS_ENV = "CINOC_MAX_WORKERS"


def _resolve_workers(max_workers: int | None, n_pending: int) -> int:
    """Nombre de threads effectif : argument > ``CINOC_MAX_WORKERS`` > CPU.

    Borné à ``[1, n_pending]`` — inutile de dépasser le nombre d'unités à exécuter.
    Une valeur invalide d'environnement est ignorée (dégradé sur le défaut CPU).
    """
    chosen = max_workers
    if chosen is None:
        raw = os.environ.get(_WORKERS_ENV)
        if raw is not None:
            try:
                chosen = int(raw)
            except ValueError:
                logger.warning(
                    "[orchestrator] %s=%r ignoré (entier attendu).", _WORKERS_ENV, raw
                )
    if chosen is None or chosen < 1:
        chosen = os.cpu_count() or 1
    return max(1, min(chosen, n_pending))


class _ProgressCounter:
    """Compteur d'unités traitées, thread-safe (pool d'exécution concurrent)."""

    def __init__(self, total: int, callback: ProgressCallback | None) -> None:
        self._total = total
        self._callback = callback
        self._done = 0
        self._lock = threading.Lock()

    def tick(self, pipeline: str, document_id: str, outcome: str) -> None:
        if self._callback is None:
            return
        with self._lock:
            self._done += 1
            done = self._done
        self._callback(
            UnitProgress(done, self._total, pipeline, document_id, outcome)
        )


def run(
    spec: RunSpec,
    *,
    registry: ModuleRegistry | None = None,
    code_version: str,
    deadline: Deadline | None = None,
    control: RunControl | None = None,
    artifact_sink: ArtifactSink | None = None,
    on_progress: ProgressCallback | None = None,
    resume_store: ResumeStore | None = None,
    max_workers: int | None = None,
    mode: RunMode = "fresh",
    repetition_id: int = 0,
    paths_root: Path | None = None,
    archived: Mapping[tuple[str, str], tuple[StepRecord, ...]] | None = None,
    derived_from: str | None = None,
    archive_verdict: Literal["integrity_only", "authenticated"] | None = None,
    scored_sink: ScoredSink | None = None,
) -> RunResult:
    """Exécute ``spec`` et renvoie le ``RunResult`` (manifeste + métriques).

    ``control`` (optionnel) porte l'**annulation coopérative** de bout en bout :
    le worker d'un job (``JobRunner``, couche 6) le déclenche, l'exécuteur le
    sonde avant chaque étape. Absent → un ``RunControl`` neutre est utilisé. À
    l'annulation, la file est arrêtée : l'étape interrompue laisse un record
    ``failed`` de motif ``step_cancelled`` (avec ce qu'elle a fait facturer), les
    unités non commencées n'en ont pas.

    ``artifact_sink`` (optionnel) reçoit les artefacts produits **avant** le
    nettoyage du workspace (URI encore lisibles) : c'est par lui qu'un LAYOUT
    produit est persisté (ex. ``SegmentationStore``) sans que l'orchestrateur
    connaisse la destination, et sans second chemin d'exécution.
    ``scored_sink`` : transmis à ``evaluate_run`` (ce que les métriques comparent,
    D-406).

    ``resume_store`` (optionnel) : cache de **records d'étape** (``app.resume``),
    écrit à la fin de chaque étape. Ce que le run en fait dépend de ``mode``,
    toujours **explicite** — jamais déduit de la présence du cache :

    - ``fresh`` : tout s'exécute ; le cache, s'il y en a un, est écrit et jamais
      lu ;
    - ``resume`` : une étape dont le record est ``ok`` ou ``truncated`` est
      relue, les autres (absentes, ``partial``, ``failed``) sont exécutées ;
    - ``rescore`` : tout est relu — échecs compris, restitués comme échecs — et
      rien ne s'exécute, ne s'écrit, ne se valide, ni ne se télécharge ; un record
      absent lève :class:`ArchiveIncompleteError`. Rien n'est sondé non plus : la
      machine qui relit n'a ni binaire ni poids à lire.

    ``archived`` (``rescore`` seulement) : les records de chaque unité
    ``(pipeline, document)`` d'une **archive scellée** (``app.archive``), relus tels
    quels — leur clé était celle de la machine d'origine, que rien ne sait recalculer
    sans son corpus. **Aucun module n'est construit** (``registry`` peut manquer) :
    les identités se lisent dans les records. ``derived_from`` : l'empreinte racine
    de cette archive, publiée au manifeste avec ``archive_verdict`` (intégrité seule, ou
    authenticité confirmée par l'ancre). Un ``rescore`` d'un cache, lui, construit
    les modules : la clé d'une étape dérive de leur définition déclarée.

    ``resume`` et ``rescore`` exigent un cache (ou ``archived``). L'évaluation, elle,
    est toujours recalculée : c'est tout l'objet. ``repetition_id`` (un entier ≥ 0,
    strict) entre dans la clé de chaque étape : une répétition ne relit jamais une
    autre, même dans un seul dossier de cache.

    ``max_workers`` (optionnel) : taille du pool de threads d'exécution. ``None``
    → ``CINOC_MAX_WORKERS`` puis ``os.cpu_count()``. ``1`` = séquentiel strict
    (référence de déterminisme). Les unités sont indépendantes ; l'assemblage
    final est **ordonné par le spec**, donc le résultat ne dépend pas du nombre de
    threads.

    ``paths_root`` : racine des chemins locaux de la spec (dossier du fichier de
    run). Le ``RunResult`` n'en porte alors aucun absolu — images, archive et
    messages d'échec y sont relatifs (``app.portable_paths``). Absente, les
    chemins passent tels que la spec les donne.
    """
    spec = expand_ladders(spec)  # échelons de l'échelle de taux (D-451)
    repetition = _checked_repetition(repetition_id)
    if mode not in ("fresh", "resume", "rescore"):
        raise OrchestrationError(f"mode {mode!r} inconnu : fresh, resume ou rescore.")
    if archived is not None and mode != "rescore":
        raise OrchestrationError(
            f"mode {mode!r} : les records d'une archive ne se relisent qu'en "
            "« rescore »."
        )
    if mode != "fresh" and resume_store is None and archived is None:
        raise OrchestrationError(
            f"mode {mode!r} : une archive est requise (--resume-dir) — sans "
            "cache, il n'y a rien à relire, et un run neuf se demande en "
            "« fresh »."
        )
    started_at = utcnow()
    run_id = spec.run_id or f"run-{started_at.strftime('%Y%m%dT%H%M%S')}"
    root = paths_root.resolve() if paths_root is not None else None
    needed = sorted(
        {step.adapter_name for pipeline in spec.pipelines for step in pipeline.steps}
    )
    modules: dict[str, Module] = {}
    if archived is None:
        if registry is None:
            raise OrchestrationError(
                "un registre de modules est requis : seule la relecture d'une "
                "archive (« archived ») s'en passe."
            )
        modules = {
            name: registry.build(name, spec.adapter_kwargs.get(name, {}))
            for name in needed
        }
    # Une seule identité par module, lue une fois : la définition de chaque étape,
    # sa clé de reprise et le manifeste en dérivent tous trois. Sa partie calculée
    # (sources, poids, binaires) se lit sur le disque, **avec ou sans cache** — pas en
    # ``rescore``, qui n'exécute ni ne valide rien. L'instantané de l'environnement,
    # lui, n'est lu que pour un record qu'on écrit.
    probe = IdentityProbe() if mode != "rescore" else None
    stored = resume_store is not None
    identities = (
        archived_identities(spec, archived)
        if archived is not None
        else module_identities(spec, modules, probe=probe)
    )
    metric_registry = metric_registry_for(spec)
    # F8, D9 : une vérité terrain référencée mais absente du disque, ou qui ne
    # se décode pas, est refusée **avant** le premier appel de moteur — jamais
    # payée pour rien.
    unusable = unusable_ground_truths(spec.corpus, spec.evaluation, metric_registry)
    if unusable:
        shown = ", ".join(f"{document} → {uri}" for document, uri in unusable[:5])
        more = f" (+{len(unusable) - 5})" if len(unusable) > 5 else ""
        raise OrchestrationError(
            f"{len(unusable)} vérité(s) terrain référencée(s) mais absente(s) du "
            f"disque ou illisible(s) : {shown}{more}. Rien n'a été exécuté."
        )
    if unlocated := unlocatable_zones(spec, metric_registry):
        raise OrchestrationError(
            "zones exclues inapplicables, un côté texte ne se situe pas sur la page "
            f"(D-437) : {' ; '.join(unlocated[:5])}. Rien n'a été exécuté."
        )
    documents = spec.corpus.documents
    total_units = len(spec.pipelines) * len(documents)
    progress = _ProgressCounter(total_units, on_progress)
    secrets = secret_values(spec.adapter_kwargs, modules)
    with TemporaryDirectory(prefix="cinoc-run-") as workspace:
        # Un dossier **par pipeline**, puis un par étape (``<ws>/<pipeline>/
        # <étape>/``, posé par l'exécuteur) : deux étapes d'un même adaptateur,
        # ou deux pipelines qui en partagent un, n'écrivent jamais le même
        # fichier. Au sein d'une étape, chaque document écrit un fichier nommé
        # par son id (``workspace_artifact_path``, stem injectif).
        workspaces = _pipeline_workspaces(Path(workspace), spec.pipelines)
        # Images **référence** (corpus curé) : matérialisées en local une fois
        # par document — les moteurs lisent un fichier, jamais une URL ; la
        # spec d'origine (→ RunResult/rapport) garde la référence épinglée. Une
        # relecture ne télécharge rien : l'empreinte déclarée suffit à retrouver
        # ses records.
        unreachable: dict[str, str]
        if mode == "rescore":
            local, unreachable = documents, {}
        else:
            local, unreachable = _materialize_remote_images(
                documents, Path(workspace) / _IMAGES_DIR, resume_store
            )
        # Chaque image et chaque vérité terrain est lue **une fois** : leur
        # empreinte fait la clé des étapes et l'identité du corpus.
        hashed = hashed_corpus(
            spec.corpus,
            {
                d.id: d.image_uri
                for d in local
                if d.image_uri is not None
                and not d.image_uri.startswith(_REMOTE_SCHEMES)
            },
            read_declared=mode != "rescore",
        )
        shas = {d.id: d.image_sha256 for d in hashed.documents}
        documents = tuple(
            d.model_copy(update={"image_sha256": shas[d.id]}) for d in local
        )
        executor = PipelineExecutor(
            code_version,
            identities,
            run_id=run_id,
            repetition_id=repetition,
            redact=lambda message: _redact(message, secrets, workspace, root),
            probe=probe if stored else None,
        )
        digests: dict[Path, str] = {}  # fichiers d'entrée déclarés, hachés une fois
        computed = {name: identity.computed for name, identity in identities.items()}
        initial = {document.id: _initial_inputs(document) for document in documents}
        ledgers: dict[tuple[str, str], UnitLedger | ArchivedLedger] = {
            (pipeline.name, document.id): (
                ArchivedLedger(
                    f"{pipeline.name} × {document.id}",
                    archived.get((pipeline.name, document.id), ()),
                )
                if archived is not None
                else UnitLedger(
                    store=resume_store,
                    mode=mode,
                    unit=f"{pipeline.name} × {document.id}",
                    pipeline_name=pipeline.name,
                    document=document,
                    modules=modules,
                    repetition_id=repetition,
                    digests=digests,
                    computed=computed,
                    probe=probe,
                )
            )
            for pipeline in spec.pipelines
            for document in documents
        }
        results: dict[tuple[str, str], DocumentExecution] = {}
        missing: list[RecordMissing] = []
        # Exécution **parallèle** des unités. OCR (sous-processus) et LLM/cloud
        # (I/O HTTP) libèrent le GIL → les threads donnent un speedup réel sans
        # sérialiser les artefacts. Un échec d'étape n'abat pas le banc : il est
        # un record ``failed``. Seule l'annulation (``RunCancelledError``) — ou
        # une panne du processus — arrête tout.
        units = [(p, d) for p in spec.pipelines for d in documents]
        if units:
            with ThreadPoolExecutor(
                max_workers=_resolve_workers(max_workers, len(units))
            ) as pool:
                future_to_unit = {
                    pool.submit(
                        executor.execute_document,
                        pipeline,
                        modules,
                        initial[document.id],
                        document_id=document.id,
                        deadline=deadline,
                        control=control,
                        workspace_uri=str(workspaces[pipeline.name]),
                        # Découpe réelle des blocs pour les étapes ``fanout`` du
                        # pipeline hybride (seg → OCR par région). Inerte hors
                        # fan-out ; PIL importé paresseusement (seul le crop l'exige).
                        cropper=crop_region,
                        ledger=ledgers[(pipeline.name, document.id)],
                        unavailable=(
                            ("infrastructure", unreachable[document.id])
                            if document.id in unreachable
                            else None
                        ),
                    ): (pipeline, document)
                    for pipeline, document in units
                }
                try:
                    for future in as_completed(future_to_unit):
                        pipeline, document = future_to_unit[future]
                        unit = (pipeline.name, document.id)
                        try:
                            execution = future.result()
                        except RecordMissing as absent:
                            missing.append(absent)
                            continue
                        results[unit] = execution
                        for record in execution.steps:
                            if record.outcome == "failed":
                                logger.warning(
                                    "[orchestrator] pipeline %r · document %r · "
                                    "étape %r échouée : %s",
                                    pipeline.name,
                                    document.id,
                                    record.step_id,
                                    record.message,
                                )
                        reread = ledgers[unit].reread
                        whole = bool(execution.steps) and len(reread) == len(
                            execution.steps
                        )
                        progress.tick(*unit, "resumed" if whole else execution.outcome)
                except BaseException:
                    # Annulation (ou panne) : on cesse de planifier — les unités
                    # non démarrées sont annulées, sans record — et on propage.
                    pool.shutdown(wait=False, cancel_futures=True)
                    raise
        if missing:
            raise _archive_incomplete(missing, resume_store)

        # Assemblage **déterministe** : ordre du spec, indépendant de l'ordre
        # d'achèvement des threads → `RunResult` byte-identique au séquentiel.
        pipeline_outputs: dict[str, dict[str, StepArtifacts]] = {}
        usage_records: list[DocumentUsage] = []
        # Les documents tels que le run les a lus : chaque vérité terrain porte
        # l'empreinte de ses octets (la filiation d'une mise en page s'y vérifie).
        hashed_documents = {d.id: d for d in hashed.documents}
        for pipeline in spec.pipelines:
            per_document: dict[str, StepArtifacts] = {}
            for document in documents:
                unit = (pipeline.name, document.id)
                execution = results[unit]
                per_document[document.id] = {
                    INITIAL_STEP_ID: initial[document.id],
                    **execution.by_step,
                }
                usage_records.append(
                    usage_line(
                        pipeline,
                        hashed_documents[document.id],
                        execution,
                        ledgers[unit],
                    )
                )
            pipeline_outputs[pipeline.name] = per_document

        completed_at = utcnow()
        modified = tuple(probe.modified()) if probe else ()
        for changed in modified:
            logger.warning(
                "[orchestrator] %s %s a changé pendant le run : les records écrits "
                "portent l'empreinte lue au début, la prochaine validation les "
                "refusera.",
                changed.kind,
                changed.name,
            )
        environment_sha256 = None
        if resume_store is not None and mode != "rescore":
            union = run_environment(r for e in results.values() for r in e.steps)
            if union is not None:
                environment_sha256 = resume_store.store_run_environment(union)
        manifest = build_manifest(
            spec,
            identities,
            code_version,
            started_at,
            completed_at,
            run_id=run_id,
            binaries=binaries_lock(
                r.definition.computed for e in results.values() for r in e.steps
            ),
            corpus=portable_corpus(hashed, root),
            derived_from=derived_from,
            archive_verdict=archive_verdict,
            environment_sha256=environment_sha256,
            modified_during_run=modified,
        )
        # Sink avant la sortie du ``with`` : les URI des artefacts (LAYOUT…)
        # pointent encore dans le workspace vivant. Best-effort côté appelant.
        if artifact_sink is not None:
            artifact_sink(pipeline_outputs, manifest)
        shares = ErrorSharesCollector(spec)  # parts d'erreurs, si demandées (D-454)
        result = evaluate_run(
            corpus=hashed,
            evaluation=spec.evaluation,
            pipeline_outputs=pipeline_outputs,
            registry=metric_registry,
            manifest=manifest,
            usage=tuple(usage_records),
            scored_sink=shares.sink(scored_sink),
        )
        return portable_result(shares.apply(result), root)


def _checked_repetition(repetition_id: int) -> int:
    """L'identifiant de répétition : un entier ≥ 0, strict (ni ``None``, ni
    booléen, ni flottant, ni chaîne)."""
    valid = isinstance(repetition_id, int) and not isinstance(repetition_id, bool)
    if not valid or repetition_id < 0:
        raise OrchestrationError(
            f"repetition_id {repetition_id!r} : un entier ≥ 0 est attendu."
        )
    return repetition_id


#: Où les images distantes sont matérialisées, dans le workspace : un nom qu'aucun
#: dossier de pipeline ne peut porter (il commence par un point).
_IMAGES_DIR = ".images"

#: Un nom de pipeline qui sert tel quel de nom de dossier ; tout autre est
#: remplacé par un nom sûr (``safe_stem``).
_PLAIN_NAME = re.compile(r"[A-Za-z0-9_-]{1,100}")


def _pipeline_workspaces(
    root: Path, pipelines: tuple[PipelineSpec, ...]
) -> dict[str, Path]:
    """Un dossier de workspace par pipeline : son nom quand il est sûr, sinon un
    nom dérivé (slug + empreinte) ; son indice s'y ajoute si deux pipelines
    tombaient sur le même dossier. Les chemins sont ainsi validés : un nom de
    pipeline ne peut ni sortir du workspace ni en désigner un autre."""
    folders: dict[str, Path] = {}
    for index, pipeline in enumerate(pipelines):
        stem = (
            pipeline.name
            if _PLAIN_NAME.fullmatch(pipeline.name)
            else safe_stem(pipeline.name)
        )
        folder = root / stem
        if folder.exists():
            folder = root / f"{stem}-{index}"
        folder.mkdir()
        folders[pipeline.name] = folder
    return folders


#: Schémas d'une image **référence** (corpus curé HF/IIIF) à matérialiser au run.
_REMOTE_SCHEMES = ("http://", "https://")
#: Suffixe de fichier image plausible (dérivé de l'URL) ; sinon repli ``.img``
#: (PIL/tesseract sniffent le contenu, l'extension n'est qu'un confort).
_SAFE_SUFFIX = re.compile(r"\.[A-Za-z0-9]{1,8}$")


def _materialize_remote_images(
    documents: tuple[DocumentRef, ...], images_dir: Path, keep: ResumeStore | None
) -> tuple[tuple[DocumentRef, ...], dict[str, str]]:
    """Télécharge les images **distantes** du corpus dans le workspace du run.

    Un corpus **curé** (HF/IIIF) porte des images en *référence* (URL épinglée),
    pas en octets : les moteurs, eux, lisent un **fichier local**. On matérialise
    donc chaque image distante **une fois par document** via le fetch durci
    (anti-SSRF, plafond ``IMAGE_MAX_BYTES``, écriture atomique) — ce qui rend
    aussi la **reprise** opérante (la clé d'une étape contient le haché des octets de
    l'image qu'elle consomme). La copie vit
    dans le workspace temporaire (nettoyé en fin de run) ; la **spec d'origine
    n'est pas réécrite** → le ``RunResult``/rapport garde l'URL de référence.

    Renvoie ``(documents exécutables, {id irrécupérable: raison})`` : une image
    injoignable n'abat pas le banc (philosophie « échec isolé d'unité ») — ses
    unités sont marquées échouées (motif ``infrastructure``), le reste tourne.
    Chaque image lue est aussi gardée dans ``keep`` (le cache), par son empreinte :
    le scellement la copie dans le sac, l'archive se rejoue sans réseau (D-404).
    """
    localized: list[DocumentRef] = []
    failed: dict[str, str] = {}
    for document in documents:
        uri = document.image_uri
        if uri is None or not uri.startswith(_REMOTE_SCHEMES):
            localized.append(document)
            continue
        images_dir.mkdir(parents=True, exist_ok=True)
        suffix = PurePosixPath(urlsplit(uri).path).suffix
        if not _SAFE_SUFFIX.fullmatch(suffix):
            suffix = ".img"
        dest = images_dir / safe_stem(document.id, suffix=suffix)
        try:
            download(uri, dest)
        except CorpusHttpError as exc:
            logger.warning(
                "[orchestrator] image distante irrécupérable (document %r) : %s",
                document.id,
                exc,
            )
            failed[document.id] = f"image distante irrécupérable : {exc}"
            localized.append(document)
            continue
        if keep is not None:
            keep.store(dest)
        localized.append(document.model_copy(update={"image_uri": str(dest)}))
    return tuple(localized), failed


#: Unités nommées au plus dans le message d'une archive incomplète.
_MISSING_SHOWN = 10


def _archive_incomplete(
    missing: list[RecordMissing], store: ResumeStore | None
) -> ArchiveIncompleteError:
    """``rescore`` : nomme les unités dont un record manque à l'archive."""
    units = sorted({absent.unit for absent in missing})
    shown = ", ".join(units[:_MISSING_SHOWN])
    if len(units) > _MISSING_SHOWN:
        shown += f", … (+{len(units) - _MISSING_SHOWN})"
    where = store.base_dir if store is not None else "l'archive"
    return ArchiveIncompleteError(
        f"relecture : {len(units)} unité(s) absente(s) de l'archive {where} — "
        f"{shown}. Une étape manque si elle n'a jamais été produite, si l'un de "
        "ses fichiers a disparu, si un fichier d'entrée lu par un module a "
        "changé, est apparu ou a disparu (sortie pré-calculée, ALTO voisin, "
        "sidecar OCR), si elle l'a été sous une autre clé (version d'un module, "
        "binaire, réglage ou endpoint différents) ou dans une autre répétition. "
        "Rien n'a été exécuté ; relancez en « resume » pour les produire."
    )


def _initial_inputs(document: DocumentRef) -> dict[ArtifactType, Artifact]:
    if document.image_uri is None:
        raise OrchestrationError(
            f"document {document.id!r} : image_uri requis (axe image→texte)."
        )
    return {
        ArtifactType.IMAGE: Artifact(
            id=f"{document.id}:initial:image",
            document_id=document.id,
            type=ArtifactType.IMAGE,
            uri=document.image_uri,
            content_hash=document.image_sha256,
        )
    }


def _redact(
    message: str,
    secrets: tuple[str, ...],
    workspace: str,
    root: Path | None = None,
) -> str:
    """Message d'échec **sans secret**, borné : il voyage avec le ``RunResult``.

    Un moteur peut citer dans son erreur ce qu'il a reçu (une URL à jeton, un
    en-tête) ; le message suit alors le même chemin que le manifeste, donc la
    même règle : le fait reste, la valeur non. Le workspace temporaire, lui,
    change à chaque run : remplacé par ``<workspace>``, il ne rend pas le
    ``RunResult`` instable (déterminisme). Un chemin sous ``root`` (l'image du
    document) y devient relatif, comme la référence d'image du ``RunResult``.
    """
    for secret in secrets:
        message = message.replace(secret, SECRET_PLACEHOLDER)
    message = message.replace(workspace, "<workspace>")
    if root is not None:
        message = relativize_message(message, root)
    # Le chemin sous le workspace garde le séparateur du système : sous Windows
    # ``<workspace>\pipeline0/dump.json``. Normalisé en ``/``, le message est le
    # même sur toutes les plateformes, comme le reste du ``RunResult``.
    message = re.sub(
        r"<workspace>[^\s'\"]*",
        lambda m: m.group(0).replace("\\", "/"),
        message,
    )
    if len(message) > MESSAGE_MAX:
        message = message[: MESSAGE_MAX - 1] + "…"
    return message


__all__ = [
    "ArchiveIncompleteError",
    "ArtifactSink",
    "OrchestrationError",
    "PipelineOutputs",
    "ProgressCallback",
    "UnitProgress",
    "run",
]
