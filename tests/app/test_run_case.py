"""Le cas d'usage unique d'un run (D-411) : contrôler, chiffrer, plafonner.

Ce qui est vérifié ici est ce qu'une personne ou un agent lit **avant** de
payer : le nombre d'appels facturés, ce qui s'en chiffre et ce qui ne s'en
chiffre pas, et le refus d'un run qui dépasse son budget — refus qui précède
tout appel de l'orchestrateur.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from cinoc.adapters.layout.saknussemm_correct import (
    BILLED_PRODUCERS,
    MODEL_PRODUCERS,
)
from cinoc.app import run_case
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.run_case import (
    BudgetError,
    check_budget,
    estimate_cost,
    execute_run,
    plan_run,
)
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.economics import load_pricing
from cinoc.interfaces.cli import main

_VUE = EvaluationView(
    name="texte",
    candidate_types=frozenset({ArtifactType.RAW_TEXT}),
    metric_names=("cer",),
)


def _spec(adapter_name: str, kwargs: dict[str, object], documents: int = 3) -> RunSpec:
    llm = adapter_name.split(":", 1)[0] in {"openai", "ollama", "mistral", "anthropic"}
    etape = PipelineStep(
        id="etape",
        kind="vlm" if llm else "ocr",
        adapter_name=adapter_name,
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.RAW_TEXT,),
    )
    return RunSpec(
        corpus=CorpusSpec(
            name="c",
            documents=tuple(
                DocumentRef(id=f"d{i}", image_uri=f"d{i}.png") for i in range(documents)
            ),
        ),
        pipelines=(
            PipelineSpec(
                name="p", initial_inputs=(ArtifactType.IMAGE,), steps=(etape,)
            ),
        ),
        evaluation=EvaluationSpec(views=(_VUE,)),
        adapter_kwargs={adapter_name: kwargs},  # type: ignore[dict-item]
    )


_GPT = {"label": "g", "model": "gpt-4o-mini", "role": "zero_shot", "max_tokens": 1000}


def _registre() -> ModuleRegistry:
    registre = ModuleRegistry()
    register_default_modules(registre)
    return registre


def test_a_local_engine_costs_no_billed_call() -> None:
    estimate = estimate_cost(_spec("tesseract:t", {"label": "t"}))
    assert estimate.billed_calls == 0
    assert estimate.steps == ()
    assert estimate.eur_bounded == 0
    check_budget(estimate, 0)  # zéro appel tient dans un budget nul


def test_a_token_model_counts_its_calls_and_bounds_only_its_output() -> None:
    estimate = estimate_cost(_spec("openai:g", _GPT), repeat=2)
    (etape,) = estimate.steps
    assert (etape.calls, etape.billing, etape.model) == (6, "tokens", "gpt-4o-mini")
    # 6 appels × 1 000 jetons de sortie au plus × 0,55 €/Mjeton (pricing.json).
    assert etape.eur_bounded == pytest.approx(6 * 1000 * 0.55 / 1e6, abs=1e-4)
    assert "entrée non bornée" in etape.basis
    assert estimate.billed_calls == 6 and estimate.calls_bounded


def test_a_page_engine_is_priced_per_page() -> None:
    estimate = estimate_cost(_spec("mistral_ocr:m", {"label": "m"}, documents=4))
    (etape,) = estimate.steps
    assert etape.billing == "pages"
    assert etape.eur_bounded == pytest.approx(4 * 3.66 / 1000, abs=1e-4)


def test_a_model_missing_from_the_price_table_is_counted_but_not_priced() -> None:
    estimate = estimate_cost(_spec("openai:g", {**_GPT, "model": "gpt-inconnu"}))
    assert estimate.billed_calls == 3
    assert estimate.eur_bounded is None
    assert "absent de la table" in estimate.steps[0].basis


def test_a_budget_is_refused_when_exceeded_and_unlimited_when_absent() -> None:
    estimate = estimate_cost(_spec("openai:g", _GPT))
    check_budget(estimate, None)
    check_budget(estimate, 3)
    with pytest.raises(BudgetError, match="3 appel"):
        check_budget(estimate, 2)


def test_a_per_region_step_cannot_run_under_a_budget() -> None:
    """Le nombre d'appels d'une étape par région n'est connu qu'après la
    segmentation : sous un budget, aucun plafond ne la borne — refus."""
    spec = _spec("openai:g", _GPT)
    pipeline = spec.pipelines[0]
    etape = pipeline.steps[0].model_copy(update={"fanout": True})
    spec = spec.model_copy(
        update={"pipelines": (pipeline.model_copy(update={"steps": (etape,)}),)}
    )
    estimate = estimate_cost(spec)
    assert not estimate.calls_bounded
    check_budget(estimate, None)
    with pytest.raises(BudgetError, match="par région"):
        check_budget(estimate, 1000)


def _corrige(producer: str) -> RunSpec:
    """Trois pages d'ALTO corrigées par ``saknussemm`` avec ``producer``."""
    layout = ArtifactType.LAYOUT
    nom = "saknussemm:m"
    etapes = (
        PipelineStep(
            id="source",
            kind="layout",
            adapter_name="alto_source",
            input_types=(ArtifactType.IMAGE,),
            output_types=(layout,),
        ),
        PipelineStep(
            id="correction",
            kind="correction",
            adapter_name=nom,
            input_types=(layout,),
            output_types=(layout,),
        ),
    )
    spec = _spec(nom, {"label": "m", "producer": producer, "model": "x"})
    return spec.model_copy(
        update={
            "pipelines": (spec.pipelines[0].model_copy(update={"steps": etapes}),)
        }
    )


@pytest.mark.parametrize("producer", ["mistral", "mistral_vision"])
def test_a_corrector_is_billed_to_the_provider_it_calls(producer: str) -> None:
    """D-415 : ``saknussemm`` appelle Mistral sous son propre nom. Il se comptait
    à zéro appel et passait sous un budget nul."""
    estimate = estimate_cost(_corrige(producer))
    (etape,) = estimate.steps
    assert (etape.step, etape.kind, etape.calls) == ("correction", "mistral", 3)
    assert not estimate.calls_bounded and estimate.eur_bounded is None
    for budget in (0, 1000):
        with pytest.raises(BudgetError, match="lot de lignes"):
            check_budget(estimate, budget)


@pytest.mark.parametrize("producer", ["rules", "ollama"])
def test_a_local_corrector_stays_free(producer: str) -> None:
    check_budget(estimate_cost(_corrige(producer)), 0)


def test_every_brick_that_reads_a_key_is_counted() -> None:
    """Une brique qui lit une clé d'API appelle un service facturé : ajoutée sans
    être connue de l'estimation, elle passerait sous un budget nul."""
    adapters = Path(run_case.__file__).parents[1] / "adapters"
    lectrices = {
        p.stem
        for p in adapters.rglob("*.py")
        if re.search(r"[A-Z]_(API_)?KEY\"", p.read_text(encoding="utf-8"))
    }
    pricing = load_pricing()
    facturees = {*pricing["token_kinds"], *pricing["cloud_page_kinds"]}
    assert lectrices - facturees == {"saknussemm_correct"}
    assert set(BILLED_PRODUCERS) == set(MODEL_PRODUCERS) - {"ollama"}
    assert set(BILLED_PRODUCERS.values()) <= facturees


def test_every_billed_call_is_reserved_on_the_budget() -> None:
    """Chaque brique facturée déclare son appel ``billable`` : sans quoi le plafond
    ne le verrait pas partir (D-417)."""
    adapters = Path(run_case.__file__).parents[1] / "adapters"
    pricing = load_pricing()
    facturees = {*pricing["token_kinds"], *pricing["cloud_page_kinds"]}
    reservent = {
        p.stem
        for p in adapters.rglob("*.py")
        if "billable=True" in p.read_text(encoding="utf-8")
    }
    assert reservent == facturees


def test_the_calls_already_engaged_count_against_the_budget() -> None:
    estimate = estimate_cost(_spec("openai:g", _GPT))
    check_budget(estimate, 6, engaged=3)
    with pytest.raises(BudgetError, match="dont 4 déjà engagé"):
        check_budget(estimate, 6, engaged=4)


def test_a_run_over_budget_is_refused_before_any_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    appels: list[object] = []
    monkeypatch.setattr(run_case, "run_orchestrator", lambda *a, **k: appels.append(a))
    with pytest.raises(BudgetError):
        execute_run(
            _spec("openai:g", _GPT), registry=_registre(), code_version="t", budget=0
        )
    assert appels == []


def test_a_plan_runs_the_checks_and_carries_the_estimate() -> None:
    plan = plan_run(_spec("openai:g", _GPT), _registre())
    assert plan.documents == 3
    assert plan.pipelines == (("p", ("vlm:openai:g",)),)
    assert plan.estimate.billed_calls == 3


def test_the_cli_shows_the_billed_calls_and_refuses_over_budget(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_case, "check_spec_models", lambda spec, *, live: ())
    config = tmp_path / "spec.yaml"
    config.write_text(
        yaml.safe_dump(_spec("openai:g", _GPT).model_dump(mode="json")),
        encoding="utf-8",
    )
    for i in range(3):
        (tmp_path / f"d{i}.png").write_bytes(b"\x89PNG\r\n\x1a\n")

    assert main(["run", str(config), "--check"]) == 0
    assert "Facturé    : 3 appel(s)" in capsys.readouterr().out

    rapport = tmp_path / "r.html"
    assert main(["run", str(config), "-o", str(rapport), "--budget", "2"]) == 1
    assert "budget de 2" in capsys.readouterr().err
    assert not rapport.exists()
