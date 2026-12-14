"""Les outils d'action du serveur MCP (couche 8) : un agent lance, suit,
annule et re-note un run — par le même cas d'usage que la CLI et le web.

**Ce qu'un agent peut lancer** : les specs qu'une personne a déposées dans un
dossier (``cinoc mcp --specs-dir``). L'agent choisit laquelle, il n'en écrit
aucune : les moteurs, les modèles, les réglages et le corpus restent ceux
qu'une personne a relus.

**Ce qu'il peut dépenser** : le budget que la personne a posé
(``cinoc mcp --budget``, zéro par défaut), en appels facturés
(``app.run_case``). Il vaut pour **tous** les runs lancés depuis le démarrage du
serveur, pas pour chacun (D-415) : les appels d'un run accepté sont engagés à son
lancement et ne sont pas rendus s'il échoue ou est annulé — une partie a pu être
payée. Il est aussi tenu **pendant** les runs (D-417) : un appel coupé puis
recommencé en consomme deux, et quand il n'en reste plus, rien ne part. Aucun
outil ne le lit en argument ni ne le relève : un run qui le dépasserait est
refusé avant tout appel.

**Ce qu'il ne touche pas** : un résultat déjà là. Chaque lancement et chaque
re-notation a son propre nom de run (celui de la spec, suivi d'un identifiant) ;
aucun fichier de résultat n'est remplacé (D-417).

Le dossier des specs est **dans** celui des rapports (ou le même) : une image se
relit depuis le dossier des rapports, par l'agent comme par la personne qui
relit ses constats sur le web ; ailleurs, aucun des deux ne la verrait (G9).

**Ce qu'il laisse** : une ligne au journal (``app.action_journal``) pour
chaque lancement, refus, annulation, re-notation et fin de run.

Sans ``--specs-dir`` — et toujours en mode public — ces outils n'existent pas :
le serveur reste en lecture seule.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cinoc.adapters.storage.job_store import JobStore
from cinoc.app import load_run_spec, resolve_code_version
from cinoc.app.action_journal import JOURNAL_NAME, ActionJournal
from cinoc.app.jobs import JobRunner
from cinoc.app.modules import (
    ModuleRegistry,
    discover_plugins,
    register_default_modules,
)
from cinoc.app.results import write_new_run_result
from cinoc.app.resume import ResumeStore
from cinoc.app.run_case import CostEstimate, check_budget, execute_run, plan_run
from cinoc.app.run_indexing import index_run_errors
from cinoc.app.variants import (
    Variants,
    VariantValue,
    describe_settings,
    is_variants_file,
    vary_spec,
)
from cinoc.domain.errors import CinocError
from cinoc.domain.run_spec import RunSpec
from cinoc.pipeline.run_control import CallBudget

if TYPE_CHECKING:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP

#: Les outils d'action, déclarés au garde-fou de parité avec ceux de lecture.
ACTION_TOOLS: tuple[str, ...] = (
    "run_plan",
    "run_launch",
    "run_status",
    "run_cancel",
    "run_rescore",
)

_SPEC_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.ya?ml")
_JOB_ID = re.compile(r"[0-9a-f]{8,64}")


#: Les réglages d'une variante : ``pipeline.étape.réglage`` → valeur.
Settings = dict[str, VariantValue]


class ActionRefusedError(CinocError):
    """Une action d'agent refusée : spec inconnue, job inconnu, budget."""


@dataclass
class AgentActions:
    """Ce dont les outils d'action ont besoin, posé par la personne qui lance
    le serveur : le dossier de specs, le budget, le lanceur et son journal."""

    reports_dir: Path
    specs_dir: Path
    budget: int
    registry: ModuleRegistry
    runner: JobRunner
    journal: ActionJournal
    #: Le plafond tenu à l'exécution, commun à tous les runs lancés ici.
    calls: CallBudget
    #: Appels prévus par les runs déjà lancés : le budget est commun à tous.
    planned: int = 0

    @property
    def engaged(self) -> int:
        """Appels engagés, au plus : ceux que les runs lancés prévoyaient, plus ceux
        qui ont échoué en ayant pu être facturés — sans dépasser le budget, que les
        appels partis ne dépassent jamais."""
        return min(self.budget, self.planned + self.calls.lost)

    @classmethod
    def build(cls, reports_dir: Path, specs_dir: Path, budget: int) -> AgentActions:
        registry = ModuleRegistry()
        register_default_modules(registry)
        discover_plugins(registry, enabled=True)  # comme la CLI : code local
        journal = ActionJournal(reports_dir / JOURNAL_NAME)
        runner = JobRunner(
            store=JobStore(),
            registry=registry,
            reports_dir=reports_dir,
            code_version=resolve_code_version(),
            archive_dir=reports_dir / "archives",
            paths_root=reports_dir,
            journal=journal,
        )
        return cls(
            reports_dir,
            specs_dir,
            budget,
            registry,
            runner,
            journal,
            CallBudget(budget),
        )

    def spec(
        self, name: str, settings: Settings | None = None
    ) -> tuple[RunSpec, Variants | None]:
        """La spec ``name`` du dossier de specs, et rien d'autre, sous ``settings``
        (pris dans sa liste de variantes, D-431) et un nom de run à elle ; avec la
        liste, s'il y en a une."""
        known = sorted(
            p.name
            for p in self.specs_dir.glob("*.y*ml")
            if not is_variants_file(p)  # une liste de variantes n'est pas une spec
        )
        if not _SPEC_NAME.fullmatch(name) or name not in known:
            raise ActionRefusedError(
                f"spec inconnue : {name!r}. Specs déposées : {', '.join(known) or '—'}."
            )
        path = self.specs_dir / name
        loaded, variants = vary_spec(
            load_run_spec(path), path, self.registry, settings or {}
        )
        run_id = f"{(loaded.run_id or 'run')[:200]}-{uuid.uuid4().hex[:12]}"
        return loaded.model_copy(update={"run_id": run_id}), variants

    def engage(self, estimate: CostEstimate) -> int:
        """Engage les appels du run sur le budget commun et rend ce dont il
        dispose ; refusé (``BudgetError``), rien n'est engagé."""
        check_budget(estimate, self.budget, engaged=self.engaged)
        left = self.budget - self.engaged
        self.planned += estimate.billed_calls
        return left

    def refuse(self, action: str, target: str, exc: CinocError) -> None:
        self.journal.record(
            actor="agent",
            transport="mcp",
            action="run_rescore" if action == "run_rescore" else "run_launch",
            target=target,
            outcome="refused",
            detail=str(exc),
        )


def register_actions(server: FastMCP, actions: AgentActions) -> None:
    """Pose les outils d'action sur ``server``."""

    @server.tool()
    def run_plan(
        spec: str, repeat: int = 1, settings: Settings | None = None
    ) -> dict[str, Any]:
        """Ce que la spec ferait, sans rien exécuter : pipelines, vues, notes,
        appels facturés et ce qui s'en chiffre ; et si ce qui reste du budget
        (``budget`` moins ``engaged``) les couvre. ``variants`` : les réglages
        qu'une personne permet de faire varier (``pipeline.étape.réglage``,
        valeurs ou bornes) ; ``settings`` en choisit, rien d'autre."""
        loaded, variants = actions.spec(spec, settings)
        plan = plan_run(loaded, actions.registry, repeat=repeat)
        try:
            check_budget(plan.estimate, actions.budget, engaged=actions.engaged)
            within, why = True, ""
        except CinocError as exc:
            within, why = False, str(exc)
        return {
            **plan.model_dump(mode="json"),
            "budget": actions.budget,
            "engaged": actions.engaged,
            "within_budget": within,
            "refusal": why,
            "variants": [] if variants is None else variants.describe(),
            "settings": dict(settings or {}),
        }

    @server.tool()
    def run_launch(spec: str, settings: Settings | None = None) -> dict[str, str]:
        """Lance la spec en tâche de fond, sous ``settings`` s'il y en a (pris
        dans ses ``variants``, voir run_plan) ; rend l'identifiant du job.
        Refusé, avant tout appel, si un réglage sort de la liste, ou si le run
        dépasse ce qui reste du budget posé par la personne, commun à tous les
        runs lancés ici — aucune variante ne le relève."""
        target = f"{spec} [{describe_settings(settings)}]" if settings else spec
        try:
            loaded, _ = actions.spec(spec, settings)
            left = actions.engage(plan_run(loaded, actions.registry).estimate)
        except CinocError as exc:
            actions.refuse("run_launch", target, exc)
            raise
        job_id = actions.runner.launch(
            lambda _ws: loaded,
            budget=left,
            calls=actions.calls,
            actor="agent",
            transport="mcp",
            target=target,
        )
        return {"job_id": job_id}

    @server.tool()
    def run_status(job_id: str) -> dict[str, Any]:
        """L'état d'un job lancé ici : avancement, rapport produit, erreur."""
        job = actions.runner.store.get(job_id)
        if job is None:
            raise ActionRefusedError(f"job inconnu : {job_id!r}.")
        return job.model_dump(mode="json")

    @server.tool()
    def run_cancel(job_id: str) -> dict[str, bool]:
        """Demande l'annulation d'un job en cours ; ce qu'il a payé reste dans
        son archive."""
        return {"cancelled": actions.runner.cancel(job_id)}

    @server.tool()
    def run_rescore(spec: str, job_id: str) -> dict[str, str]:
        """Re-note, sans appeler aucun moteur, l'archive d'un job lancé ici,
        sous les vues de ``spec`` ; rend le nom du nouveau rapport et ce qu'est
        devenu son index des erreurs (``built``, ``not_indexable``, ``failed``)."""
        target = f"{spec} ← {job_id}"
        try:
            archive = actions.reports_dir / "archives" / job_id
            if not _JOB_ID.fullmatch(job_id) or not archive.is_dir():
                raise ActionRefusedError(f"aucune archive pour le job {job_id!r}.")
            loaded, _ = actions.spec(spec)
            (result,), _ = execute_run(
                loaded,
                registry=actions.registry,
                code_version=resolve_code_version(),
                mode="rescore",
                resume_store=ResumeStore(archive),
                paths_root=actions.reports_dir,
            )
            run_id = result.manifest.run_id
            result_path = actions.reports_dir / f"{run_id}.json"
            write_new_run_result(result, result_path)
        except CinocError as exc:
            actions.refuse("run_rescore", target, exc)
            raise
        actions.journal.record(
            actor="agent",
            transport="mcp",
            action="run_rescore",
            target=target,
            outcome="done",
            detail=run_id,
        )
        indexed = index_run_errors(
            result_path,
            loaded,
            resume_dir=archive,
            registry=actions.registry,
            code_version=resolve_code_version(),
            paths_root=actions.reports_dir,
        )
        if indexed.state != "not_indexable":
            actions.journal.record(
                actor="agent",
                transport="mcp",
                action="error_index",
                target=run_id,
                outcome="done" if indexed.state == "built" else "failed",
                detail=indexed.detail,
            )
        return {
            "run": run_id,
            "error_index": indexed.state,
            "error_index_detail": indexed.detail,
        }


__all__ = ["ACTION_TOOLS", "ActionRefusedError", "AgentActions", "register_actions"]
