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
sortie** d'un modèle au jeton (``max_tokens`` × tarif de sortie). Une brique qui
appelle un fournisseur sous un autre nom que le sien (``saknussemm`` et son
producteur Mistral) est comptée à ce fournisseur (D-415). L'entrée d'un
modèle au jeton n'est pas bornée avant l'appel (elle dépend de l'image) : le
montant le dit, il ne l'invente pas.

**Le budget est un nombre d'appels facturés** (:func:`check_budget`) : la
seule quantité que l'on sait borner **avant** le run, sans hypothèse sur les
jetons d'une image. Un dépassement est **refusé, pas averti** ; une étape dont
le nombre d'appels n'est pas connu avant le run — répétée par région
(``fanout``), ou un correcteur qui appelle le modèle par lots de lignes — est
refusée sous un budget. ``engaged`` : les appels déjà engagés sur ce budget par
les runs précédents (un agent en lance plusieurs, D-415). ``None`` : pas de plafond —
c'est le choix d'une personne qui lance elle-même son run (``cinoc run`` sans
``--budget``) ; un agent reçoit le budget que la personne a posé, zéro par
défaut (``cinoc mcp --budget``), et n'a aucun moyen de le relever.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from cinoc.adapters.layout.saknussemm_correct import BILLED_PRODUCERS
from cinoc.adapters.llm._base import DEFAULT_MAX_TOKENS
from cinoc.app import spec_coherence as coherence
from cinoc.app.ladder import expand_ladders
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
from cinoc.pipeline.run_control import CallBudget, RunControl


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
    #: Appels prévus : un par document et par répétition, au moins ; exactement, si
    #: ``unbounded`` est vide et qu'aucun appel coupé n'est recommencé.
    calls: int
    #: Pourquoi le nombre d'appels n'est pas connu avant le run ; ``""`` : il
    #: l'est.
    unbounded: str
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
    #: Faux si le nombre d'appels d'une étape facturée n'est pas connu.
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
    notes += coherence.producer_notes(spec)
    check_spec_settings(spec, registry)
    return notes


def _provider(kind: str, settings: Mapping[str, object]) -> tuple[str, str]:
    """``(fournisseur, pourquoi le nombre d'appels par page est inconnu)`` d'une
    brique. Le nom de la brique est celui du fournisseur, sauf pour
    ``saknussemm``, dont le **producteur** appelle le modèle, en autant d'appels
    que la page a de lots de lignes."""
    if kind != "saknussemm":
        return kind, ""
    provider = BILLED_PRODUCERS.get(str(settings.get("producer", "")))
    if provider is None:
        return kind, ""
    return provider, "le correcteur appelle le modèle lot de lignes par lot de lignes"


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
            settings = spec.adapter_kwargs.get(step.adapter_name, {})
            kind, unbounded = _provider(step.adapter_name.split(":", 1)[0], settings)
            if step.fanout:
                unbounded = "l'étape se répète par région"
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
                    unbounded=unbounded,
                    # Un plafond d'euros sur un nombre d'appels inconnu mentirait.
                    eur_bounded=None if eur is None or unbounded else round(eur, 4),
                    basis=unbounded or basis,
                )
            )
    amounts = [s.eur_bounded for s in steps]
    return CostEstimate(
        currency=str(pricing["meta"].get("currency", "EUR")),
        pricing_date=str(pricing["meta"].get("last_updated", "")),
        billed_calls=sum(s.calls for s in steps),
        calls_bounded=not any(s.unbounded for s in steps),
        steps=tuple(steps),
        eur_bounded=(
            None
            if any(a is None for a in amounts)
            else round(sum(a for a in amounts if a is not None), 4)
        ),
    )


def check_budget(
    estimate: CostEstimate, budget: int | None, *, engaged: int = 0
) -> None:
    """Refuse un run qui, ajouté aux ``engaged`` appels déjà engagés, dépasserait
    ``budget`` appels facturés (G8). ``None`` : pas de plafond."""
    if budget is None or estimate.billed_calls == 0:
        return
    if not estimate.calls_bounded:
        step = next(s for s in estimate.steps if s.unbounded)
        raise BudgetError(
            f"étape facturée {step.step!r} ({step.kind}) : {step.unbounded}, son "
            "nombre d'appels n'est pas connu avant le run et ne se borne pas sous un "
            f"budget de {budget} appel(s)."
        )
    if estimate.billed_calls + engaged > budget:
        already = f", dont {engaged} déjà engagé(s)" if engaged else ""
        raise BudgetError(
            f"{estimate.billed_calls} appel(s) facturé(s) pour un budget de "
            f"{budget}{already} : run refusé, rien n'a été exécuté. Seule une "
            "personne relève un budget."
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
            for v in expand_ladders(spec).evaluation.views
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
    comme :func:`run_repeatedly`.

    Le budget borne aussi l'**exécution** (D-417) : chaque tentative facturable se
    réserve sur ``control.calls`` (posé ici s'il ne l'est pas déjà), celles qui
    recommencent un appel coupé comprises."""
    check_run(spec, registry)
    if mode != "rescore":
        check_budget(estimate_cost(spec, repeat=repeat), budget)
        if budget is not None:
            control = control if control is not None else RunControl()
            if control.calls is None:
                control.calls = CallBudget(budget)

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
