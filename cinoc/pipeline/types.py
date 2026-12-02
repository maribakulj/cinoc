"""Types d'exécution de la couche 4 : ``RunContext``, ``StepOutput``,
``StepRecord`` et ``DocumentExecution``.

``RunContext`` est le contexte propagé à chaque ``Module.execute`` : identité du
document, version de code (provenance), nom du pipeline, ``Deadline``
coopérative. ``StepRecord`` est l'**unité d'enregistrement** d'une exécution :
une étape, son issue, ses artefacts, sa consommation, le modèle servi, sa
définition déclarée et la clé sous laquelle on la retrouve (K3, § 2.2) ;
``DocumentExecution`` n'est que la suite des records d'un document, dont
l'issue, la consommation et le pool se **déduisent**. Concerns d'exécution →
couche 4 ; ils font paire avec ``RunControl`` (raison pour laquelle ils ne
vivent pas en ``domain``).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cinoc.domain.artifacts import (
    Artifact,
    ArtifactType,
    StepArtifacts,
    latest_by_type,
)
from cinoc.domain.deadline import Deadline
from cinoc.domain.errors import UNDECLARED, Undeclared
from cinoc.domain.usage import (
    FailureReason,
    LineOutcomes,
    ResourceUsage,
    StepIssue,
    UnitOutcome,
)
from cinoc.pipeline.fingerprint import StepDefinition, StepEnvironment


class RunContext(BaseModel):
    """Contexte d'exécution d'une étape, pour un document donné.

    Immuable. La ``Deadline`` se sérialise via ``remaining_seconds`` (cf.
    ``domain.deadline``), donc reste transposable entre process.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=256)
    code_version: str = Field(min_length=1, max_length=128)
    pipeline_name: str = Field(min_length=1, max_length=128)
    workspace_uri: str | None = Field(default=None, max_length=2048)
    deadline: Deadline = Field(default_factory=Deadline.infinite)


@dataclass(frozen=True)
class StepOutput:
    """Sortie d'un ``Module.execute`` : artefacts produits + consommation.

    ``artifacts`` contient tous les ``output_types`` déclarés (contrat module).
    ``usage`` ne porte que ce que le module **sait** (jetons d'un appel LLM) —
    la durée de l'étape est mesurée par l'**exécuteur**, jamais par le module.

    ``truncation`` dit pourquoi la sortie est **coupée** (un LLM arrêté par son
    plafond de jetons), ``None`` si elle est complète — ou si le module ne peut
    pas le savoir. Une sortie coupée reste une sortie : ses artefacts sont rendus
    et notés, et l'étape est marquée ``truncated`` au lieu de passer pour
    complète. Seul le module le sait (il lit la réponse native) : c'est donc lui
    qui le déclare, comme ses jetons.

    ``served_models`` : c'est le **module** qui sait s'il a appelé un modèle
    distant, et ce que la réponse en dit. Le ou les modèles que le fournisseur
    dit avoir **servis** (``response.model``) — pas l'alias demandé, qui peut
    désigner un autre modèle d'un mois à l'autre ; plusieurs valeurs pour un
    fan-out (un appel par région) ou un lot de correction. ``()`` pour un moteur
    sans modèle servi (local) : il **exige** une étape qui ne facture rien. ``None``
    quand un modèle **distant** a été appelé et que sa réponse ne dit pas lequel :
    publié « inconnu », jamais le modèle demandé. Un module qui ne déclare rien
    (``UNDECLARED``, le défaut) et qui a **facturé** (jetons, pages) est « inconnu »
    (``None``), en succès comme en échec ; qui n'a rien facturé, local (``()``). Un
    ``()`` **déclaré** par une étape qui a facturé est contredit par sa facture :
    ``None`` — :func:`resolve_served`. Aucune autre copie n'en est stockée.

    ``partial`` : une raison non vide dit que la sortie est **incomplète** (des
    régions ou des lignes perdues) ; ``line_outcomes`` : l'issue de chaque ligne
    d'une correction structurée. Seul le module le sait : il les déclare.
    """

    artifacts: Mapping[ArtifactType, Artifact]
    usage: ResourceUsage | None = None
    truncation: str | None = None
    served_models: tuple[str, ...] | None | Undeclared = UNDECLARED
    partial: str | None = None
    line_outcomes: LineOutcomes | None = None
    #: Le fan-out a **scindé** des lignes à séparateurs (issue informative
    #: ``line_split`` : rien n'est perdu, l'issue du record reste ``ok``).
    line_split: bool = False


def resolve_served(
    declared: tuple[str, ...] | None | Undeclared, billed: ResourceUsage | None
) -> tuple[str, ...] | None:
    """Les modèles servis d'une étape : ce que le module **déclare**, sinon
    « inconnu » (``None``) s'il a facturé — un appel distant a eu lieu —, ``()``
    (local) s'il n'a rien facturé (I7)."""
    charged = billed is not None and billed != ResourceUsage()
    if isinstance(declared, Undeclared):
        return None if charged else ()
    # ``()`` (local) déclaré, mais la facture le contredit : l'inconnu est publié.
    return None if declared == () and charged else declared


def combine_served(
    declared: Iterable[tuple[str, ...] | None],
) -> tuple[str, ...] | None:
    """Les modèles servis de plusieurs appels : l'union triée, ou ``None`` dès
    qu'un appel n'a pas dit lequel l'a servi (« inconnu » l'emporte : on ne
    publie pas comme connue une liste dont on ignore une part)."""
    models: set[str] = set()
    for part in declared:
        if part is None:
            return None
        models.update(part)
    return tuple(sorted(models))


class StepRecord(BaseModel):
    """L'enregistrement d'**une étape** pour **un** document (K3, § 2.2).

    ``outcome`` est l'issue de l'étape — ``ok``, ``truncated``, ``partial`` (un
    record à la fois coupé et partiel est ``partial``, comme l'unité) ou
    ``failed``, avec son ``reason`` codé et son ``message`` (sans secret :
    l'exécuteur le caviarde avant qu'il ne soit écrit). Une étape en échec ne
    publie aucun artefact, mais ``usage`` garde ce qu'elle a fait **facturer** ;
    celui d'une étape réussie porte la durée mesurée par l'exécuteur et les
    jetons remontés par le module. ``step_issues`` est l'ensemble **trié** des
    issues déclarées (``partial``, ``truncated``) et ``line_outcomes`` les issues
    de lignes d'une correction structurée (§ 2.1 f) : lus par l'évaluation, jamais
    reconstruits. ``served_models`` : voir :class:`StepOutput`.

    ``definition`` est la définition de l'étape (partie déclarée : brique,
    version, réglages envoyés ; partie calculée : sources, poids, binaires),
    ``environment`` l'instantané du processus à la fin de l'étape — l'une et
    l'autre se **valident** avant qu'un record soit relu (``CONTRATS.md`` § 2.2) —,
    ``lookup_key`` la clé sous laquelle ce record se retrouve, et ``produced_in``
    le ``(run_id, repetition_id)`` du run qui l'a produit — qu'une relecture ne
    change pas. Sans sonde (appel direct de l'exécuteur), l'environnement est vide.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    step_id: str = Field(min_length=1, max_length=128)
    outcome: UnitOutcome
    reason: FailureReason | None = None
    message: str | None = Field(default=None, max_length=2000)
    artifacts: dict[ArtifactType, Artifact] = Field(default_factory=dict)
    usage: ResourceUsage = Field(default_factory=ResourceUsage)
    served_models: tuple[str, ...] | None = ()
    definition: StepDefinition
    environment: StepEnvironment = Field(default_factory=StepEnvironment)
    lookup_key: str = Field(min_length=1)
    produced_in: tuple[str, int]
    step_issues: tuple[StepIssue, ...] = ()
    #: Les types **déclarés** que la réponse n'a pas contenus (un réglage les
    #: demandait : une mise en page que Mistral OCR n'a pas rendue), triés. L'issue
    #: reste ``ok`` : l'étape est allée au bout ; les vues qui lisent ce type ont la
    #: disponibilité ``output_missing``, les autres restent disponibles.
    missing_outputs: tuple[ArtifactType, ...] = ()
    line_outcomes: LineOutcomes | None = None
    #: Les SHA-256 des **octets** des fichiers d'entrée que le module déclare lire
    #: pour ce document (hook ``files_read``), triés et sans doublon — ce que la clé
    #: ne permet pas de relire. C'est ainsi que la filiation d'une mise en page se
    #: vérifie sur les records seuls (§ 2.4 d) : une étape qui a lu les octets de
    #: la vérité terrain les cite ici.
    reads: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _coherent(self) -> StepRecord:
        if (self.outcome == "failed") != (self.reason is not None):
            raise ValueError(
                "StepRecord : un motif d'échec accompagne une issue « failed », "
                f"et elle seule (issue {self.outcome!r}, motif {self.reason!r})."
            )
        if self.outcome == "failed" and self.artifacts:
            raise ValueError("StepRecord : une étape en échec ne publie rien.")
        if list(self.step_issues) != sorted(set(self.step_issues)):
            raise ValueError("StepRecord : step_issues est un ensemble trié.")
        if list(self.reads) != sorted(set(self.reads)):
            raise ValueError("StepRecord : reads est un ensemble trié.")
        if list(self.missing_outputs) != sorted(
            set(self.missing_outputs), key=lambda t: t.value
        ):
            raise ValueError("StepRecord : missing_outputs est un ensemble trié.")
        expected: UnitOutcome = (
            "failed"
            if self.outcome == "failed"
            else "partial"
            if "partial" in self.step_issues
            else "truncated"
            if "truncated" in self.step_issues
            else "ok"
        )
        if self.outcome != expected:
            raise ValueError(
                f"StepRecord : l'issue {self.outcome!r} ne suit pas ses issues "
                f"déclarées {self.step_issues!r}."
            )
        return self


@dataclass(frozen=True)
class DocumentExecution:
    """Résultat de l'exécution d'un pipeline sur **un** document : la suite des
    ``StepRecord`` de ses étapes, dans l'ordre. C'est tout ce qui est stocké ;
    l'issue, la consommation et le pool s'en **déduisent** — une structure,
    plusieurs lectures.

    Une étape en échec est un record ``failed``, **le dernier** : l'amont garde
    ses records et ses artefacts (F2), l'aval n'a pas de record — il n'a pas été
    atteint. Les entrées initiales ne sont pas une étape : aucun record.
    """

    steps: tuple[StepRecord, ...] = ()

    @property
    def failed_step(self) -> StepRecord | None:
        """Le record de l'étape en échec, s'il y en a une."""
        return next((r for r in self.steps if r.outcome == "failed"), None)

    @property
    def outcome(self) -> UnitOutcome:
        """L'issue de l'unité : ``failed`` si une étape a échoué, sinon
        ``partial`` (la part manquante l'emporte sur la coupure), ``truncated``
        ou ``ok``."""
        outcomes = {r.outcome for r in self.steps}
        for outcome in ("failed", "partial", "truncated"):
            if outcome in outcomes:
                return outcome  # type: ignore[return-value]
        return "ok"

    @property
    def reason(self) -> FailureReason | None:
        failed = self.failed_step
        return None if failed is None else failed.reason

    @property
    def message(self) -> str | None:
        """Le message de l'étape en échec, sinon celui des étapes incomplètes,
        chacun nommant son étape."""
        failed = self.failed_step
        if failed is not None:
            return failed.message
        parts = [
            f"étape {r.step_id!r} : {r.message}" for r in self.steps if r.message
        ]
        return "; ".join(parts) or None

    @property
    def usage(self) -> ResourceUsage:
        """Consommation **de tous les records** de l'unité : somme ``None``-tolérante
        (ce que l'étape fautive a fait facturer comprise). Ce que **ce run** a engagé
        — et ce qu'il a relu d'un run antérieur, qu'on n'additionne jamais — se
        sépare dans la ligne d'exécution (``orchestrator``, A12)."""
        total = ResourceUsage()
        for record in self.steps:
            total = total.merged_with(record.usage)
        return total

    @property
    def by_step(self) -> StepArtifacts:
        """``{id d'étape : {type : artefact}}``, dans l'ordre d'exécution."""
        return {r.step_id: r.artifacts for r in self.steps}

    @property
    def artifacts(self) -> dict[ArtifactType, Artifact]:
        """Le pool : dernier artefact par type, dans l'ordre d'exécution."""
        return latest_by_type(self.by_step)


__all__ = [
    "DocumentExecution",
    "RunContext",
    "StepOutput",
    "StepRecord",
    "combine_served",
]
