"""``PipelineExecutor`` — exécute une ``PipelineSpec`` sur un document.

Mono-document, séquentiel : résout les entrées de chaque étape (DAG via
``inputs_from``, sinon dernière version par type), appelle ``Module.execute``,
puis **estampille la provenance** (``code_version``, ``parameters_hash`` = empreinte
de la définition de l'étape) et le ``produced_by_step`` sur chaque artefact
produit — le module n'a pas à connaître ces concerns. L'annulation coopérative
est vérifiée avant chaque étape.

**L'étape est l'unité d'enregistrement** (K3, § 2.2) : chacune laisse un
``StepRecord`` — réussie, coupée, partielle, en échec ou interrompue —, rendu
durable par le ``StepLedger`` (couche 6) **avant** que la suivante ne démarre. Un
échec est un record ``failed`` et le dernier : l'amont garde ses records et ses
artefacts, l'aval n'est pas atteint. Seule l'annulation du run (``RunCancelledError``)
sort de l'exécuteur : après avoir laissé son record ``failed`` de motif
``step_cancelled``, avec ce que l'étape a fait facturer.

Une étape ``fanout=True`` (reconnaissance par région) exécute son module **une
fois par région** du ``LAYOUT`` d'entrée et réassemble un ``LAYOUT`` rempli
(délégué à ``execute_region_fanout``). L'orchestration multi-documents (threads,
timeout) vit dans l'orchestrateur ; l'exécuteur reste **mono-document**, sans état
mutable propre (la sonde d'identité mémoïse, sans effet sur les résultats), donc sûr
à appeler depuis plusieurs threads. Chaque étape écrit dans son **propre** dossier,
``<workspace>/<étape>/`` : deux étapes d'un même adaptateur ne se partagent jamais
un fichier de sortie.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from cinoc.domain.artifacts import (
    SIDECAR_TYPES,
    Artifact,
    ArtifactType,
    latest_by_type,
)
from cinoc.domain.deadline import Deadline
from cinoc.domain.errors import (
    UNDECLARED,
    AdapterStepError,
    ArtifactIntegrityError,
    CallBudgetExceeded,
    CinocError,
    DeadlineExceeded,
    RunCancelledError,
    Undeclared,
)
from cinoc.domain.pipeline import INITIAL_STEP_ID, PipelineSpec, PipelineStep
from cinoc.domain.provenance import ProvenanceRecord
from cinoc.domain.usage import FailureReason, ResourceUsage, StepIssue, UnitOutcome
from cinoc.pipeline.environment import IdentityProbe
from cinoc.pipeline.fanout import RegionCropper, execute_region_fanout
from cinoc.pipeline.fingerprint import (
    ModuleIdentity,
    StepDefinition,
    StepEnvironment,
    verify_integrity,
)
from cinoc.pipeline.ledger import StepLedger, UnboundLedger
from cinoc.pipeline.line_fanout import execute_line_fanout
from cinoc.pipeline.protocols import Module
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import (
    DocumentExecution,
    RunContext,
    StepOutput,
    StepRecord,
    resolve_served,
)


class PipelineStepError(CinocError):
    """Une étape n'a pas pu s'exécuter (module, entrée ou sortie manquante)."""


class UndeclaredOutputError(PipelineStepError):
    """Le module a rendu un type que **son étape** ne déclare pas (« produit ⊆
    déclaré », § 2.1) : l'étape est en échec, motif ``undeclared_output_type``."""


#: Erreurs qui font échouer **une étape** — donc l'unité — sans arrêter le run.
#: L'annulation (``RunCancelledError``) n'en est pas : elle arrête tout.
UNIT_FAILURES: tuple[type[CinocError], ...] = (AdapterStepError, PipelineStepError)

#: Ce que l'exécuteur écrit d'une étape interrompue qui n'a pas de message.
_CANCELLED = "étape interrompue par l'annulation du run."


def failure_reason(exc: CinocError) -> FailureReason:
    """Motif codé d'un échec d'étape, lu sur la **classe** de l'erreur.

    ``DeadlineExceeded`` avant ``AdapterStepError`` (elle en hérite) : une étape
    arrêtée à expiration n'est pas un moteur en panne (pilote D-281, D3) ; de même
    ``CallBudgetExceeded`` (D-417).
    ``UndeclaredOutputError`` avant ``PipelineStepError`` : un type rendu sans être
    déclaré. ``PipelineStepError`` : l'exécuteur n'a pas pu câbler l'étape (entrée
    introuvable, sortie déclarée non produite, brique inadaptée).
    ``RunCancelledError`` : l'étape est interrompue.
    """
    if isinstance(exc, RunCancelledError):
        return "step_cancelled"
    if isinstance(exc, DeadlineExceeded | CallBudgetExceeded):
        return "cancelled"
    if isinstance(exc, UndeclaredOutputError):
        return "undeclared_output_type"
    if isinstance(exc, PipelineStepError):
        return "unsupported"
    return "engine"


def _identity_text(message: str) -> str:
    return message


class PipelineExecutor:
    """Exécute les pipelines déclaratives sur des artefacts initiaux.

    ``identities`` : l'identité de chaque module (``adapter_name`` →
    :class:`ModuleIdentity`), calculée **une fois** par l'appelant, la même pour la
    clé de reprise et le manifeste. Un module absent de la table (appel direct) n'est
    identifié que par sa ``version``.

    ``run_id`` et ``repetition_id`` disent dans quel run, à quelle répétition, les
    records produits ici l'ont été (``produced_in``). ``redact`` caviarde un
    message (secrets, chemin du workspace) **avant** qu'il n'entre dans un record
    — donc avant qu'il ne soit écrit : l'exécuteur ignore ce qui est secret.
    ``probe`` : l'instantané du processus (``StepEnvironment``) pris à la fin de
    chaque étape ; sans elle (appel direct, test), l'environnement est vide.
    """

    def __init__(
        self,
        code_version: str,
        identities: Mapping[str, ModuleIdentity] | None = None,
        *,
        run_id: str = "run",
        repetition_id: int = 0,
        redact: Callable[[str], str] = _identity_text,
        probe: IdentityProbe | None = None,
    ) -> None:
        if not code_version:
            raise CinocError("PipelineExecutor : code_version vide.")
        self._code_version = code_version
        self._identities = dict(identities or {})
        self._run_id = run_id
        self._repetition_id = repetition_id
        self._redact = redact
        self._probe = probe

    def execute_document(
        self,
        spec: PipelineSpec,
        modules: Mapping[str, Module],
        initial_inputs: Mapping[ArtifactType, Artifact],
        *,
        document_id: str,
        deadline: Deadline | None = None,
        control: RunControl | None = None,
        workspace_uri: str | None = None,
        cropper: RegionCropper | None = None,
        ledger: StepLedger | None = None,
        unavailable: tuple[FailureReason, str] | None = None,
    ) -> DocumentExecution:
        """Exécute ``spec`` ; renvoie la suite des records de ses étapes.

        ``cropper`` (couche 5, injecté par l'app) active le découpage réel des
        blocs dans les étapes ``fanout`` (pipeline hybride seg→OCR par bloc).
        La **durée** de chaque étape est mesurée ici (horloge monotone, source
        unique) puis fusionnée avec les jetons remontés par les modules.

        ``workspace_uri`` est la racine du pipeline : chaque étape écrit dans
        ``<workspace_uri>/<id de l'étape>/``. ``ledger`` (couche 6) retrouve un
        record déjà produit et rend chaque nouveau record durable ; sans lui,
        rien n'est relu ni conservé. ``unavailable`` dit que l'entrée de ce
        document n'a pas pu être obtenue (image distante injoignable) : la
        première étape est en échec de ce motif, rien n'est exécuté ni conservé.

        Les entrées initiales ne sont pas une étape : elles n'ont pas de record
        (elles sont les ``unit_inputs`` de la première).
        """
        ctrl = control if control is not None else RunControl()
        dl = deadline if deadline is not None else Deadline.infinite()
        book = ledger if ledger is not None else UnboundLedger(
            spec.name, document_id, self._repetition_id
        )
        by_step: dict[str, dict[ArtifactType, Artifact]] = {
            INITIAL_STEP_ID: dict(initial_inputs)
        }
        records: list[StepRecord] = []
        for index, step in enumerate(spec.steps):
            ctrl.raise_if_cancelled()
            record = self._record(
                step,
                spec,
                modules,
                by_step,
                document_id=document_id,
                deadline=dl,
                control=ctrl,
                workspace_uri=workspace_uri,
                cropper=cropper,
                ledger=book,
                unavailable=unavailable if index == 0 else None,
            )
            records.append(record)
            if record.outcome == "failed":
                break
            by_step[step.id] = dict(record.artifacts)
        return DocumentExecution(steps=tuple(records))

    # -- une étape -----------------------------------------------------------

    def _record(
        self,
        step: PipelineStep,
        spec: PipelineSpec,
        modules: Mapping[str, Module],
        by_step: Mapping[str, dict[ArtifactType, Artifact]],
        *,
        document_id: str,
        deadline: Deadline,
        control: RunControl,
        workspace_uri: str | None,
        cropper: RegionCropper | None,
        ledger: StepLedger,
        unavailable: tuple[FailureReason, str] | None,
    ) -> StepRecord:
        """Le record de ``step`` : relu du ledger, ou produit — et rendu durable."""
        module = modules.get(step.adapter_name)
        definition = StepDefinition.of(step, self._identity(step, module))
        failure: tuple[FailureReason, str] | None = unavailable
        inputs: dict[ArtifactType, Artifact] = {}
        sources: dict[str, Artifact] = {}
        if failure is None and module is None:
            failure = (
                "unsupported",
                f"étape {step.id!r} : module {step.adapter_name!r} "
                "absent du registre.",
            )
        if failure is None:
            try:
                if step.merge_from:
                    sources = self._merge_sources(step, by_step)
                else:
                    inputs = self._resolve_inputs(step, by_step)
            except PipelineStepError as exc:
                failure = ("unsupported", str(exc))
        consumed = [*inputs.values(), *sources.values()]
        if unavailable is not None:
            # Rien à retrouver ni à conserver : l'entrée n'existe pas.
            return self._failed(
                step,
                definition,
                UnboundLedger(spec.name, document_id, self._repetition_id).key(
                    step, definition, consumed
                ),
                unavailable,
                None,
            )
        key = ledger.key(step, definition, consumed)
        reads = ledger.reads(step)
        reused = ledger.reuse(key, step)
        if reused is not None:
            return reused
        if failure is not None:
            record = self._failed(step, definition, key, failure, None, reads=reads)
            ledger.commit(record)
            return record
        assert module is not None  # failure l'aurait porté
        context = RunContext(
            document_id=document_id,
            code_version=self._code_version,
            pipeline_name=spec.name,
            deadline=deadline,
            workspace_uri=self._step_workspace(workspace_uri, step),
        )
        started = time.monotonic()
        try:
            if step.merge_from:
                output = self._run_merge(step, module, sources, context, control)
            elif step.fanout:
                output = self._run_fanout(
                    step, module, inputs, context, control, cropper
                )
            else:
                output = module.execute(inputs, dict(step.params), context, control)
            stamped = self._stamp(output, step, definition)
            missing = self._check_outputs(step, module, stamped)
        except RunCancelledError as exc:
            record = self._failed(
                step,
                definition,
                key,
                ("step_cancelled", str(exc) or _CANCELLED),
                exc.billed,
                reads=reads,
            )
            ledger.commit(record)
            raise
        except UNIT_FAILURES as exc:
            record = self._failed(
                step,
                definition,
                key,
                (failure_reason(exc), str(exc)),
                getattr(exc, "billed", None),
                getattr(exc, "served_models", UNDECLARED),
                reads=reads,
            )
            ledger.commit(record)
            return record
        try:
            verify_integrity(stamped)
        except ArtifactIntegrityError as exc:
            # Un module qui déclare une empreinte qui n'est pas celle de ses octets
            # met son étape en échec — avec ou sans cache : même spec, même issue.
            record = self._failed(
                step,
                definition,
                key,
                ("engine", str(exc)),
                output.usage,
                output.served_models,
                reads=reads,
            )
            ledger.commit(record)
            return record
        record = self._succeeded(
            step,
            definition,
            key,
            output,
            stamped,
            missing,
            ResourceUsage(duration_seconds=time.monotonic() - started),
            reads,
        )
        ledger.commit(record)
        return record

    def _succeeded(
        self,
        step: PipelineStep,
        definition: StepDefinition,
        key: str,
        output: StepOutput,
        stamped: Mapping[ArtifactType, Artifact],
        missing: Sequence[ArtifactType],
        measured: ResourceUsage,
        reads: tuple[str, ...],
    ) -> StepRecord:
        # Les issues **déclarées** par l'étape : une coupure et une part
        # manquante se disent chacune, et l'issue du record est la plus grave.
        issues: set[StepIssue] = set()
        said: list[str] = []
        if output.partial is not None:
            issues.add("partial")
            said.append(output.partial)
        if output.truncation is not None:
            issues.add("truncated")
            said.append(output.truncation)
        if output.line_split:
            # Informative : l'issue du record ne change pas (rien n'est perdu).
            issues.add("line_split")
        if missing:
            # Le type que le réglage demandait et que la réponse n'a pas contenu :
            # l'étape est allée au bout (issue inchangée), le record le dit.
            said.append(
                "output_missing : " + ", ".join(sorted(t.value for t in missing))
            )
        outcome: UnitOutcome = (
            "partial"
            if "partial" in issues
            else "truncated"
            if "truncated" in issues
            else "ok"
        )
        declared = resolve_served(output.served_models, output.usage)
        served = None if declared is None else tuple(sorted(set(declared)))
        return StepRecord(
            step_id=step.id,
            outcome=outcome,
            message=self._redact("; ".join(said)) if said else None,
            artifacts=dict(stamped),
            usage=measured.merged_with(output.usage),
            served_models=served,
            definition=definition,
            environment=self._environment(definition),
            lookup_key=key,
            produced_in=(self._run_id, self._repetition_id),
            step_issues=tuple(sorted(issues)),  # type: ignore[arg-type]
            missing_outputs=tuple(sorted(missing, key=lambda t: t.value)),
            line_outcomes=output.line_outcomes,
            reads=reads,
        )

    def _failed(
        self,
        step: PipelineStep,
        definition: StepDefinition,
        key: str,
        failure: tuple[FailureReason, str],
        billed: ResourceUsage | None,
        served: tuple[str, ...] | None | Undeclared = UNDECLARED,
        *,
        reads: tuple[str, ...] = (),
    ) -> StepRecord:
        """Le record d'une étape en échec : aucun artefact, pour seule
        consommation ce qu'elle a fait **facturer**, sans durée mesurée. Modèle
        servi : ce que l'erreur du module déclare ; à défaut « inconnu » (``None``)
        si l'étape a facturé — un appel distant a eu lieu —, ``()`` sinon (D8)."""
        reason, message = failure
        served = resolve_served(served, billed)
        return StepRecord(
            step_id=step.id,
            outcome="failed",
            reason=reason,
            message=self._redact(message),
            usage=billed if billed is not None else ResourceUsage(),
            served_models=served,
            definition=definition,
            environment=self._environment(definition),
            lookup_key=key,
            produced_in=(self._run_id, self._repetition_id),
            reads=reads,
        )

    def _environment(self, definition: StepDefinition) -> StepEnvironment:
        """L'instantané du processus à la fin de l'étape (ses binaires compris)."""
        probe = self._probe
        if probe is None:
            return StepEnvironment()
        return probe.snapshot(tuple(definition.computed.binaries))

    @staticmethod
    def _step_workspace(workspace_uri: str | None, step: PipelineStep) -> str | None:
        """``<workspace du pipeline>/<id de l'étape>`` : l'isolation physique de
        l'étape (F1). L'id d'étape est un nom sûr (``[A-Za-z0-9_-]``). Le workspace
        appartient à l'appelant : l'exécuteur n'y crée le dossier de l'étape que si
        le workspace **existe**, et ne crée jamais le workspace lui-même — un chemin
        arbitraire (``/work``) n'est ni créé ni refusé, seulement désigné."""
        if workspace_uri is None:
            return None
        root = Path(workspace_uri)
        folder = root / step.id
        if root.is_dir():
            folder.mkdir(exist_ok=True)
        return str(folder)

    def _merge_sources(
        self,
        step: PipelineStep,
        by_step: Mapping[str, Mapping[ArtifactType, Artifact]],
    ) -> dict[str, Artifact]:
        """Les avis que réunit une étape de fusion, par étape source.

        ``inputs_from`` ne nomme qu'une source par type. Les avis sont donc pris
        dans ``by_step``, qui les garde **tous** — la donnée existait déjà, seule
        la façon de la demander manquait.
        """
        (attendu,) = tuple(step.input_types)
        sources: dict[str, Artifact] = {}
        for source in step.merge_from:
            produits = by_step.get(source)
            if produits is None:
                raise PipelineStepError(
                    f"étape {step.id!r} : source {source!r} inconnue — une "
                    "fusion ne peut nommer qu'une étape déjà exécutée."
                )
            artefact = produits.get(attendu)
            if artefact is None:
                raise PipelineStepError(
                    f"étape {step.id!r} : la source {source!r} ne produit pas "
                    f"de {attendu.value!r}."
                )
            sources[source] = artefact
        return sources

    def _run_merge(
        self,
        step: PipelineStep,
        module: object,
        sources: dict[str, Artifact],
        context: RunContext,
        ctrl: RunControl,
    ) -> StepOutput:
        """Réunit les sorties de plusieurs étapes en une seule."""
        if not hasattr(module, "execute_merge"):
            raise PipelineStepError(
                f"étape {step.id!r} : {step.adapter_name!r} n'est pas une brique "
                "de fusion (pas d'``execute_merge``). Une étape déclarant "
                "``merge_from`` exige un module qui sache réunir plusieurs avis."
            )
        return module.execute_merge(  # type: ignore[attr-defined,no-any-return]
            sources, dict(step.params), context, ctrl
        )

    def _run_fanout(
        self,
        step: PipelineStep,
        module: Module,
        inputs: Mapping[ArtifactType, Artifact],
        context: RunContext,
        control: RunControl,
        cropper: RegionCropper | None,
    ) -> StepOutput:
        layout = inputs.get(ArtifactType.LAYOUT)
        image = inputs.get(ArtifactType.IMAGE)
        if layout is None or image is None:
            raise PipelineStepError(
                f"étape {step.id!r} (fanout) : entrées LAYOUT et IMAGE requises."
            )
        # ``fanout_unit: line`` : les lignes d'une segmentation donnée, regreffées
        # dans sa structure (« lignes figées », D-321).
        run = (
            execute_line_fanout
            if step.fanout_unit == "line"
            else execute_region_fanout
        )
        return run(
            layout_artifact=layout,
            page_image=image,
            recognizer=module,
            context=context,
            control=control,
            params=dict(step.params),
            # ``crop`` déclaré par l'étape : OCR réel par bloc → découpe ; sinon
            # (``precomputed``) image page entière + ``region_id``, aucun pixel lu.
            cropper=cropper if step.crop else None,
        )

    def _resolve_inputs(
        self,
        step: PipelineStep,
        by_step: Mapping[str, Mapping[ArtifactType, Artifact]],
    ) -> dict[ArtifactType, Artifact]:
        # Sans source nommée : la dernière version du type (le pool). Une source
        # nommée est lue telle quelle — ``INITIAL_STEP_ID`` compris, qui désigne
        # les entrées initiales et non l'artefact qu'une étape a mis à leur
        # place (D-404, F2 : une ablation qui nomme l'original le reçoit).
        pool = latest_by_type(by_step)
        resolved: dict[ArtifactType, Artifact] = {}
        for t in step.input_types:
            src = step.inputs_from.get(t)
            if src is None:
                art = pool.get(t)
            else:
                art = by_step.get(src, {}).get(t)
            if art is None:
                raise PipelineStepError(
                    f"étape {step.id!r} : entrée {t.value!r} introuvable."
                )
            resolved[t] = art
        return resolved

    def _identity(self, step: PipelineStep, module: Module | None) -> ModuleIdentity:
        """L'identité du module de ``step`` (table de l'appelant, sinon sa version)."""
        identity = self._identities.get(step.adapter_name)
        if identity is not None:
            return identity
        return ModuleIdentity(module.version if module is not None else "")

    def _stamp(
        self, output: StepOutput, step: PipelineStep, definition: StepDefinition
    ) -> dict[ArtifactType, Artifact]:
        # Déterminisme : l'identité d'un artefact = content_hash + (code_version,
        # parameters_hash). Le timestamp wall-clock de ProvenanceRecord est de la
        # métadonnée, EXCLUE de l'identité (cf. ProvenanceRecord.is_compatible_with)
        # et jamais rendue dans RunResult/HTML. (Journal D-012.) ``parameters_hash``
        # est l'empreinte de la définition de l'étape. Le modèle servi n'est PAS
        # estampillé ici : il vit dans le record de l'étape.
        provenance = ProvenanceRecord(
            code_version=self._code_version,
            parameters_hash=definition.fingerprint,
        )
        return {
            t: art.model_copy(
                update={"produced_by_step": step.id, "provenance": provenance}
            )
            for t, art in output.artifacts.items()
        }

    def _check_outputs(
        self,
        step: PipelineStep,
        module: Module,
        outputs: Mapping[ArtifactType, Artifact],
    ) -> list[ArtifactType]:
        """Produit = déclaré : ni un type produit non déclaré, ni un type déclaré
        non produit. Les annexes (:data:`SIDECAR_TYPES`) voyagent sans être
        déclarées. Un type déclaré **absent** n'est toléré que s'il est de ceux
        que **les réglages** du module font produire (``OUTPUTS_BY_SETTING``) :
        le réglage le demandait, la réponse ne l'a pas contenu (une mise en page
        sans bloc). Il est alors rendu, et le record le nomme."""
        declared = set(step.output_types)
        by_setting = set(getattr(module, "OUTPUTS_BY_SETTING", {}).values())
        missing = [t for t in step.output_types if t not in outputs]
        for absent in missing:
            if absent not in by_setting:
                raise PipelineStepError(
                    f"étape {step.id!r} : sortie déclarée {absent.value!r} "
                    "non produite."
                )
        extra = sorted(t.value for t in set(outputs) - declared - SIDECAR_TYPES)
        if extra:
            raise UndeclaredOutputError(
                f"étape {step.id!r} : sortie non déclarée {', '.join(extra)} — "
                "une étape déclare les types qu'elle produit "
                f"(déclarés : {', '.join(sorted(t.value for t in declared))})."
            )
        return missing


__all__ = [
    "UNIT_FAILURES",
    "PipelineExecutor",
    "PipelineStepError",
    "UndeclaredOutputError",
    "failure_reason",
]
