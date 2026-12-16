"""``JobRunner`` — exécute un run **en arrière-plan**, annulable (couche 6).

Le lanceur de fond : on lance ``orchestrator.run`` dans un
thread *daemon*, on suit son état dans le ``JobStore`` (couche 5), et on câble
l'**annulation coopérative** via ``RunControl`` (couche 4) — un ``cancel`` HTTP
déclenche le signal que l'exécuteur sonde entre deux étapes.

Le corpus est matérialisé par un *builder* dans un workspace temporaire **propre
au job**, vivant le temps du run puis nettoyé : le run lit ses fichiers avant la
fin. Le ``RunResult`` est écrit en JSON dans ``reports_dir`` → il apparaît
aussitôt dans la vitrine read-only existante (preuve de bout en bout).

La progression fine est diffusée via le journal du ``JobStore`` (SSE côté web).

**Cache** : avec un ``archive_dir`` (le web le place dans ``app/data_dir``),
chaque job écrit ses sorties dans ``<archive_dir>/<job_id>`` — le cache de
reprise du run : sidecars natifs, issues, records d'étape. Un dossier **par
job**, pas un cache partagé entre runs : un corpus re-déposé sous les mêmes
images mais d'autres sorties pré-calculées se verrait resservir les anciennes
(la clé hache l'image, pas les fichiers qu'un module ``precomputed`` lit à
côté), et deux visiteurs d'une instance publique partageraient leurs sorties.
Ce dossier est un cache, pas une archive (K4) : il se re-note sur le serveur par
``cinoc run --resume-dir <dossier> --offline``, et se scelle en archive par
``cinoc archive seal``.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from tempfile import TemporaryDirectory

from cinoc.adapters.storage.history_store import HistoryStore
from cinoc.adapters.storage.job_store import JobState, JobStore
from cinoc.adapters.storage.publisher import NoopPublisher, ResultPublisher
from cinoc.app.action_journal import Action, ActionJournal, Actor, Outcome, Transport
from cinoc.app.alto_store import AltoStore
from cinoc.app.history import record_run
from cinoc.app.modules.registry import ModuleRegistry
from cinoc.app.orchestrator import PipelineOutputs, UnitProgress
from cinoc.app.results import write_new_run_result
from cinoc.app.resume import ResumeStore
from cinoc.app.run_case import execute_run
from cinoc.app.run_indexing import IndexOutcome, index_run_errors
from cinoc.app.segmentation import SegmentationStore
from cinoc.app.variance import variance_path_for
from cinoc.domain.artifacts import Artifact, ArtifactType, latest_by_type
from cinoc.domain.errors import CinocError, RunCancelledError
from cinoc.domain.layout import CanonicalLayout
from cinoc.domain.pipeline import INITIAL_STEP_ID
from cinoc.domain.run import RunManifest
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.result import RunResult
from cinoc.pipeline.run_control import CallBudget, RunControl

logger = logging.getLogger(__name__)

#: Construit le ``RunSpec`` d'un job en matérialisant son corpus dans le
#: workspace fourni (vivant le temps du run).
SpecBuilder = Callable[[Path], RunSpec]


class JobRunner:
    """Lance et suit des runs asynchrones, écrivant leurs ``RunResult``."""

    def __init__(
        self,
        *,
        store: JobStore,
        registry: ModuleRegistry,
        reports_dir: Path,
        code_version: str,
        publisher: ResultPublisher | None = None,
        history_store: HistoryStore | None = None,
        segmentation_store: SegmentationStore | None = None,
        alto_store: AltoStore | None = None,
        archive_dir: Path | None = None,
        paths_root: Path | None = None,
        journal: ActionJournal | None = None,
    ) -> None:
        self._store = store
        self._registry = registry
        self._reports_dir = reports_dir
        self._code_version = code_version
        #: Persistance : pousse le RunResult vers un dépôt distant. Inactif
        #: par défaut (``NoopPublisher``) → aucun effet réseau sans secret.
        self._publisher = publisher if publisher is not None else NoopPublisher()
        #: Historique longitudinal : enregistre les agrégats de chaque run
        #: terminé. ``None`` → pas de suivi (collaborateur facultatif).
        self._history = history_store
        #: Segmentation : persiste les ``LAYOUT`` produits (aperçu du lanceur).
        #: ``None`` → pas de persistance de mise en page (facultatif).
        self._segmentation = segmentation_store
        #: Export ALTO : persiste les ``ALTO_XML`` produits (téléchargeables par
        #: run). ``None`` → pas d'export ALTO (facultatif).
        self._alto = alto_store
        #: Archive par job (cache de reprise du run). ``None`` → les sorties
        #: meurent avec le workspace, sidecars compris.
        self._archive_dir = archive_dir
        #: Racine des corpus déposés : le ``RunResult`` publié y rapporte ses
        #: chemins au lieu de citer ceux du serveur (``app.portable_paths``).
        self._paths_root = paths_root
        #: Journal des actions (G6) : lancement, annulation et fin de chaque job.
        #: ``None`` → pas de journal (tests, usages hors station).
        self._journal = journal
        self._who: dict[str, tuple[Actor, Transport]] = {}
        self._controls: dict[str, RunControl] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._lock = threading.Lock()

    @property
    def store(self) -> JobStore:
        """Le ``JobStore`` lu par le web pour restituer l'état des jobs."""
        return self._store

    @property
    def registry(self) -> ModuleRegistry:
        """Les briques avec lesquelles les jobs s'exécutent — et se planifient."""
        return self._registry

    def launch(
        self,
        build_spec: SpecBuilder,
        *,
        budget: int | None = None,
        calls: CallBudget | None = None,
        repeat: int = 1,
        actor: Actor = "person",
        transport: Transport = "web",
        target: str = "",
    ) -> str:
        """Crée un job, démarre son thread, renvoie son identifiant.

        ``budget`` : plafond d'appels facturés (``app.run_case``) ; dépassé, le
        job échoue avant tout appel. ``None`` : pas de plafond. ``calls`` : le
        plafond tenu à l'exécution, quand plusieurs jobs le partagent. ``repeat`` :
        passages de la même spec ; le rapport porte le dernier, la fourchette est
        écrite à côté (``app.variance``). ``actor``,
        ``transport`` et ``target`` (ce qui est lancé) vont au journal."""
        job = self._store.create()
        control = RunControl(calls=calls)
        thread = threading.Thread(
            target=self._execute,
            args=(job.id, build_spec, control, budget, repeat),
            name=f"cinoc-job-{job.id[:8]}",
            daemon=True,
        )
        with self._lock:
            self._controls[job.id] = control
            self._threads[job.id] = thread
            self._who[job.id] = (actor, transport)
        self._log(job.id, "run_launch", "accepted", f"{target} · budget {budget}")
        thread.start()
        return job.id

    def cancel(self, job_id: str) -> bool:
        """Demande l'annulation coopérative du job. ``False`` si inconnu/fini."""
        with self._lock:
            control = self._controls.get(job_id)
        job = self._store.get(job_id)
        if control is None or job is None or job.state.is_terminal:
            return False
        control.trigger_cancel()
        self._log(job_id, "run_cancel", "accepted")
        return True

    def _log(
        self, job_id: str, action: Action, outcome: Outcome, detail: str = ""
    ) -> None:
        if self._journal is None:
            return
        with self._lock:
            actor, transport = self._who.get(job_id, ("person", "web"))
        self._journal.record(
            actor=actor,
            transport=transport,
            action=action,
            target=job_id,
            outcome=outcome,
            detail=detail,
        )

    def cancel_all(self, timeout: float = 30.0) -> None:
        """Annule **tous** les jobs en cours et attend leur fin (``timeout`` par
        job). Posé à l'arrêt du serveur (``SIGINT`` compris) : un job ne démarre plus
        d'étape, et ce qu'il a payé est dans son archive (record ``step_cancelled``)
        au lieu de mourir avec le processus."""
        with self._lock:
            ids = tuple(self._controls)
        for job_id in ids:
            self.cancel(job_id)
        for job_id in ids:
            self.join(job_id, timeout)

    def join(self, job_id: str, timeout: float = 10.0) -> bool:
        """Attend la fin du thread du job (usage tests). ``True`` si terminé."""
        with self._lock:
            thread = self._threads.get(job_id)
        if thread is None:
            return False
        thread.join(timeout)
        return not thread.is_alive()

    def _execute(
        self,
        job_id: str,
        build_spec: SpecBuilder,
        control: RunControl,
        budget: int | None = None,
        repeat: int = 1,
    ) -> None:
        self._store.update(job_id, state=JobState.RUNNING)
        try:
            with TemporaryDirectory(prefix="cinoc-job-") as workspace:
                spec = build_spec(Path(workspace))

                passage = 0

                def _on_repetition(index: int) -> None:
                    nonlocal passage
                    passage = index

                def _on_progress(unit: UnitProgress) -> None:
                    self._store.progress(
                        job_id,
                        passage * unit.total + unit.done,
                        repeat * unit.total,
                        pipeline=unit.pipeline,
                        document_id=unit.document_id,
                        outcome=unit.outcome,
                    )

                # Le cas d'usage unique (D-411) : les contrôles et le budget
                # de tout run, puis l'orchestrateur.
                results, variance = execute_run(
                    spec,
                    registry=self._registry,
                    code_version=self._code_version,
                    budget=budget,
                    control=control,
                    artifact_sink=self._persist_artifacts,
                    on_progress=_on_progress,
                    resume_store=(
                        ResumeStore(self._archive_dir / job_id)
                        if self._archive_dir is not None
                        else None
                    ),
                    # Un job lance un run neuf, dans une archive qui est la sienne :
                    # tout s'exécute, l'archive est écrite et jamais relue.
                    mode="fresh",
                    paths_root=self._paths_root,
                    repeat=repeat,
                    on_repetition=_on_repetition,
                )
                result = results[-1]
                self._reports_dir.mkdir(parents=True, exist_ok=True)
                run_id = result.manifest.run_id
                result_path = self._reports_dir / f"{run_id}.json"
                write_new_run_result(result, result_path)
                if repeat > 1:
                    variance_path_for(result_path).write_text(
                        variance.model_dump_json(indent=2), encoding="utf-8"
                    )
                # Dans le workspace : la spec y lit encore son corpus.
                indexed = self._index_safe(job_id, spec, result_path)
                published_url = self._publish_safe(run_id, result_path)
                self._record_safe(result)
        except RunCancelledError:
            self._store.update(job_id, state=JobState.CANCELLED)
            self._log(job_id, "run_end", "cancelled")
        except CinocError as exc:
            logger.warning("[jobs] run %s échoué : %s", job_id, exc)
            self._store.update(job_id, state=JobState.FAILED, error=str(exc))
            self._log(job_id, "run_end", "failed", str(exc))
        except Exception as exc:
            # Catch-all **intentionnel** (vérifié Lot G) : un thread worker ne doit
            # jamais mourir en silence — toute erreur inattendue du run est tracée
            # et le job passe FAILED (jamais bloqué en RUNNING).
            logger.warning("[jobs] run %s erreur inattendue : %s", job_id, exc)
            self._store.update(job_id, state=JobState.FAILED, error=str(exc))
            self._log(job_id, "run_end", "failed", str(exc))
        else:
            self._store.update(
                job_id,
                state=JobState.DONE,
                report_name=run_id,
                published_url=published_url,
                error_index=indexed.state,
                error_index_detail=indexed.detail,
            )
            self._log(job_id, "run_end", "done", run_id)

    def _persist_artifacts(
        self, outputs: PipelineOutputs, manifest: RunManifest
    ) -> None:
        """Sink des artefacts durables (best-effort) : ``LAYOUT`` (→ segmentation)
        et ``ALTO_XML`` (→ export téléchargeable). Un seul exécuteur : ces artefacts
        sont produits par le run et le workspace temporaire les détruit — on les
        capte ici avant nettoyage. Sans store dédié, ou run sans l'artefact → no-op.
        Un échec n'abat pas le run (son ``RunResult`` est l'output)."""
        for pipeline_name, per_document in outputs.items():
            for document_id, by_step in per_document.items():
                artifacts = latest_by_type(by_step)
                page = by_step.get(INITIAL_STEP_ID, {}).get(ArtifactType.IMAGE)
                self._persist_layout(pipeline_name, document_id, artifacts, page)
                self._persist_alto(
                    manifest.run_id, pipeline_name, document_id, artifacts
                )

    def _persist_layout(
        self,
        pipeline_name: str,
        document_id: str,
        artifacts: Mapping[ArtifactType, Artifact],
        page: Artifact | None = None,
    ) -> None:
        """Persiste un ``LAYOUT`` produit dans le ``SegmentationStore`` (viz),
        avec l'image de la page — l'aperçu la dessine sous les régions, et
        sans elle son SVG pointait vers une image absente (404)."""
        if self._segmentation is None:
            return
        layout_art = artifacts.get(ArtifactType.LAYOUT)
        if layout_art is None or layout_art.uri is None:
            return
        try:
            layout = CanonicalLayout.model_validate_json(
                Path(layout_art.uri).read_bytes()
            )
            if page is not None and page.uri is not None:
                source = Path(page.uri)
                self._segmentation.save(
                    layout,
                    image_ext=source.suffix.lower() or None,
                    image_bytes=source.read_bytes(),
                )
            else:
                self._segmentation.save(layout)
        except (OSError, ValueError) as exc:
            logger.warning(
                "[jobs] persistance LAYOUT (%s/%s) échouée : %s",
                pipeline_name, document_id, exc,
            )

    def _persist_alto(
        self,
        run_id: str,
        pipeline_name: str,
        document_id: str,
        artifacts: Mapping[ArtifactType, Artifact],
    ) -> None:
        """Persiste un ``ALTO_XML`` produit dans l'``AltoStore`` (export par run)."""
        if self._alto is None:
            return
        alto_art = artifacts.get(ArtifactType.ALTO_XML)
        if alto_art is None or alto_art.uri is None:
            return
        try:
            self._alto.save(
                run_id, document_id, pipeline_name, Path(alto_art.uri).read_bytes()
            )
        except OSError as exc:
            logger.warning(
                "[jobs] persistance ALTO (%s/%s) échouée : %s",
                pipeline_name, document_id, exc,
            )

    def _index_safe(
        self, job_id: str, spec: RunSpec, result_path: Path
    ) -> IndexOutcome:
        """L'index des erreurs du run, depuis l'archive du job (D-426) : un échec
        est dit au job et au journal, il ne fait **pas** échouer le run."""
        archive = self._archive_dir
        try:
            outcome = index_run_errors(
                result_path,
                spec,
                resume_dir=archive / job_id if archive is not None else None,
                registry=self._registry,
                code_version=self._code_version,
                paths_root=self._paths_root,
            )
        except Exception as exc:
            # Catch-all **intentionnel**, comme l'historique : le résultat est déjà
            # écrit ; une erreur inattendue de l'index ne marque pas FAILED un run
            # réussi. Elle est tracée, et dite au job.
            logger.warning("[jobs] index des erreurs de %s : %s", job_id, exc)
            outcome = IndexOutcome(state="failed", detail=str(exc))
        if outcome.state != "not_indexable":
            self._log(
                job_id,
                "error_index",
                "done" if outcome.state == "built" else "failed",
                outcome.detail,
            )
        return outcome

    def _record_safe(self, result: RunResult) -> None:
        """Enregistre le run dans l'historique (best-effort) : un échec d'écriture
        ne fait **pas** échouer le run — son résultat est déjà écrit et publié."""
        if self._history is None:
            return
        try:
            record_run(self._history, result)
        except Exception as exc:
            # Catch-all **intentionnel** (vérifié Lot G) : l'historique est un
            # effet secondaire. Le narrower laisserait une erreur inattendue
            # remonter au catch-all worker et marquer FAILED un run pourtant
            # **réussi** (RunResult déjà écrit + publié). On trace, on n'échoue pas.
            logger.warning(
                "[jobs] historique de %s échoué : %s", result.manifest.run_id, exc
            )

    def _publish_safe(self, run_id: str, result_path: Path) -> str | None:
        """Publie le résultat (best-effort) : un échec réseau ne fait PAS échouer
        le run — le résultat local est déjà écrit."""
        try:
            return self._publisher.publish(run_id, result_path)
        except Exception as exc:
            # Catch-all **intentionnel** (vérifié Lot G) : `publish` est un effet
            # secondaire au comportement variable (réseau, dépôt distant, impls
            # tierces). Une publication ratée ne doit jamais faire échouer un run
            # réussi (résultat local déjà écrit). On trace, on renvoie None.
            logger.warning("[jobs] publication de %s échouée : %s", run_id, exc)
            return None


__all__ = ["JobRunner", "SpecBuilder"]
