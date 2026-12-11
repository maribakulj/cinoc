"""Un run : un seul cas d'usage (couche 6) — contrôler, planifier, estimer,
exécuter.

La CLI assemblait un run elle-même (contrôles, mode, répétitions, appel de
l'orchestrateur) ; le web avait son chemin ; un agent en aurait eu un
troisième. Ce module est le chemin unique (D-411) : chaque transport y passe,
et un contrôle ajouté ici vaut pour tous.

**Le coût est annoncé avant** (G8, ``PLAN_STATION.md``). :func:`estimate_cost`
compte les appels **facturés** que le run ferait — une étape d'un fournisseur
que la table de tarifs (``pricing.json``) facture au jeton ou à la page — et
chiffre ce qui se borne avant l'appel : le prix d'une page, et le **plafond de
sortie** d'un modèle au jeton (``max_tokens`` × tarif de sortie). L'entrée d'un
modèle au jeton n'est pas bornée avant l'appel (elle dépend de l'image) : le
montant le dit, il ne l'invente pas.

**Le budget est un nombre d'appels facturés** (:func:`check_budget`) : la
seule quantité que l'on sait borner **avant** le run, sans hypothèse sur les
jetons d'une image. Un dépassement est **refusé, pas averti** ; une étape
répétée par région (``fanout``) fait un nombre d'appels inconnu avant la
segmentation : sous un budget, elle est refusée. ``None`` : pas de plafond —
c'est le choix d'une personne qui lance elle-même son run (``cinoc run`` sans
``--budget``) ; un agent reçoit le budget que la personne a posé, zéro par
défaut (``cinoc mcp --budget``), et n'a aucun moyen de le relever.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from cinoc.adapters.llm._base import DEFAULT_MAX_TOKENS
from cinoc.app import spec_coherence as coherence
from cinoc.app.models import check_spec_models
from cinoc.app.modules import ModuleRegistry
from cinoc.app.modules.registry import check_spec_settings
from cinoc.app.orchestrator import ArtifactSink, ProgressCallback
from cinoc.app.orchestrator import run as run_orchestrator
from cinoc.app.qc_recipe import qc_check_notes
from cinoc.app.resume import ResumeStore, RunMode
from cinoc.app.variance import VarianceSummary, run_repeatedly
from cinoc.domain.errors import CinocError
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.economics import load_pricing
from cinoc.evaluation.result import RunResult
from cinoc.pipeline.run_control import RunControl


class BudgetError(CinocError):
    """Le run ferait plus d'appels facturés que son budget : refusé."""


class BilledStep(BaseModel):
    """Une étape facturée d'un pipeline et ce qu'elle coûterait au plus."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str
    step: str
    kind: str
    model: str | None
    billing: Literal["tokens", "pages"]
    #: Appels au moins (une fois par document et par répétition) ; exactement,
    #: sauf ``per_region``.
    calls: int
    #: Une fois par région : le nombre d'appels n'est connu qu'après la
    #: segmentation.
    per_region: bool
    #: Ce qui se chiffre avant l'appel : le prix des pages, ou le plafond de
    #: sortie d'un modèle au jeton ; ``None`` si le tarif manque.
    eur_bounded: float | None
    basis: str


class CostEstimate(BaseModel):
    """Ce qu'un run engagerait, chiffré avant tout appel (G8)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    currency: str
    pricing_date: str
    billed_calls: int
    #: Faux si une étape facturée se répète par région.
    calls_bounded: bool
    steps: tuple[BilledStep, ...]
    #: Somme de ce qui se chiffre ; ``None`` si un tarif manque.
    eur_bounded: float | None


class RunPlan(BaseModel):
    """Ce qu'un run **ferait**, sans rien exécuter (``cinoc run --check``)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    corpus: str
    documents: int
    pipelines: tuple[tuple[str, tuple[str, ...]], ...]
    views: tuple[tuple[str, tuple[str, ...], str | None], ...]
    notes: tuple[str, ...]
    independence: str | None
    estimate: CostEstimate


def check_run(
    spec: RunSpec, registry: ModuleRegistry, *, live_models: bool = False
) -> tuple[str, ...]:
    """Les contrôles qu'un run passe avant tout appel, pour tout transport :
    cohérence du montage, modèles nommés (``live_models`` : offerts
    maintenant), réglages déclarés. Refuse en levant ; rend les notes."""
    coherence.check(spec)
    notes = check_spec_models(spec, live=live_models) + qc_check_notes(spec)
    notes += coherence.views_without_truth(spec)
    check_spec_settings(spec, registry)
    return notes


def estimate_cost(spec: RunSpec, *, repeat: int = 1) -> CostEstimate:
    """Les appels facturés de ``spec`` et ce qui s'en chiffre avant le run."""
    pricing = load_pricing()
    token_kinds = set(pricing.get("token_kinds", ()))
    page_kinds = pricing.get("cloud_page_kinds", {})
    models = pricing.get("cloud_models", {})
    calls = len(spec.corpus.documents) * max(repeat, 1)
    steps: list[BilledStep] = []
    for pipeline in spec.pipelines:
        for step in pipeline.steps:
            kind = step.adapter_name.split(":", 1)[0]
            settings = spec.adapter_kwargs.get(step.adapter_name, {})
            model = settings.get("model")
            model_name = str(model) if model is not None else None
            if kind in page_kinds:
                rate = float(page_kinds[kind]["eur_per_1k_pages"])
                eur: float | None = calls * rate / 1000
                basis = f"{calls} page(s) × {rate} €/1000 pages"
                billing: Literal["tokens", "pages"] = "pages"
            elif kind in token_kinds:
                billing = "tokens"
                price = models.get(f"{kind}/{model_name}")
                ceiling = int(str(settings.get("max_tokens", DEFAULT_MAX_TOKENS)))
                if price is None:
                    eur = None
                    basis = f"{kind}/{model_name} absent de la table de tarifs"
                else:
                    out = float(price["output_eur_per_mtok"])
                    eur = calls * ceiling * out / 1e6
                    basis = (
                        f"sortie au plus : {calls} appel(s) × {ceiling} jetons × "
                        f"{out} €/Mjeton ; entrée non bornée avant l'appel"
                    )
            else:
                continue
            steps.append(
                BilledStep(
                    pipeline=pipeline.name,
                    step=step.id,
                    kind=kind,
                    model=model_name,
                    billing=billing,
                    calls=calls,
                    per_region=step.fanout,
                    eur_bounded=None if eur is None else round(eur, 4),
                    basis=basis,
                )
            )
    amounts = [s.eur_bounded for s in steps]
    return CostEstimate(
        currency=str(pricing["meta"].get("currency", "EUR")),
        pricing_date=str(pricing["meta"].get("last_updated", "")),
        billed_calls=sum(s.calls for s in steps),
        calls_bounded=not any(s.per_region for s in steps),
        steps=tuple(steps),
        eur_bounded=(
            None
            if any(a is None for a in amounts)
            else round(sum(a for a in amounts if a is not None), 4)
        ),
    )


def check_budget(estimate: CostEstimate, budget: int | None) -> None:
    """Refuse un run qui dépasserait ``budget`` appels facturés (G8).
    ``None`` : pas de plafond."""
    if budget is None or estimate.billed_calls == 0:
        return
    if not estimate.calls_bounded:
        raise BudgetError(
            "une étape facturée se répète par région : son nombre d'appels n'est "
            f"connu qu'après la segmentation, il ne se borne pas sous un budget de "
            f"{budget} appel(s)."
        )
    if estimate.billed_calls > budget:
        raise BudgetError(
            f"{estimate.billed_calls} appel(s) facturé(s) pour un budget de "
            f"{budget} : run refusé, rien n'a été exécuté. Seule une personne "
            "relève un budget."
        )


def plan_run(
    spec: RunSpec,
    registry: ModuleRegistry,
    *,
    live_models: bool = False,
    repeat: int = 1,
) -> RunPlan:
    """Ce qu'un run ferait, contrôlé et chiffré, sans rien exécuter."""
    notes = check_run(spec, registry, live_models=live_models)
    return RunPlan(
        corpus=spec.corpus.name,
        documents=len(spec.corpus.documents),
        pipelines=tuple(
            (p.name, tuple(f"{s.kind}:{s.adapter_name}" for s in p.steps))
            for p in spec.pipelines
        ),
        views=tuple(
            (v.name, tuple(v.metric_names), v.target_step)
            for v in spec.evaluation.views
        ),
        notes=notes,
        independence=coherence.independence_note(spec),
        estimate=estimate_cost(spec, repeat=repeat),
    )


def execute_run(
    spec: RunSpec,
    *,
    registry: ModuleRegistry,
    code_version: str,
    budget: int | None = None,
    mode: RunMode = "fresh",
    resume_store: ResumeStore | None = None,
    control: RunControl | None = None,
    artifact_sink: ArtifactSink | None = None,
    max_workers: int | None = None,
    paths_root: Path | None = None,
    on_progress: ProgressCallback | None = None,
    repeat: int = 1,
    on_repetition: Callable[[int], None] | None = None,
) -> tuple[tuple[RunResult, ...], VarianceSummary]:
    """Contrôle, vérifie le budget (sauf une re-notation, qui n'appelle aucun
    moteur), puis exécute ``repeat`` fois. Rend ``(résultats, fourchette)``
    comme :func:`run_repeatedly`."""
    check_run(spec, registry)
    if mode != "rescore":
        check_budget(estimate_cost(spec, repeat=repeat), budget)

    def once(index: int) -> RunResult:
        if on_repetition is not None:
            on_repetition(index)
        return run_orchestrator(
            spec,
            registry=registry,
            code_version=code_version,
            control=control,
            # Un seul dossier pour toutes les répétitions : la répétition entre
            # dans la clé de chaque étape, aucune ne relit une autre.
            resume_store=resume_store,
            mode=mode,
            repetition_id=index,
            artifact_sink=artifact_sink,
            max_workers=max_workers,
            paths_root=paths_root,
            on_progress=on_progress,
        )

    return run_repeatedly(once, repeat)


__all__ = [
    "BilledStep",
    "BudgetError",
    "CostEstimate",
    "RunPlan",
    "check_budget",
    "check_run",
    "estimate_cost",
    "execute_run",
    "plan_run",
]
