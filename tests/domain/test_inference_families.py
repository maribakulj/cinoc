"""``EvaluationSpec.hypotheses`` : la famille déclarée avant l'expérience
(``CONTRATS.md`` § 2.1 d, B4, Q1), refusée au chargement quand elle est incohérente.
"""

from __future__ import annotations

import pytest
import yaml
from pydantic import ValidationError

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.errors import CinocError
from cinoc.domain.evaluation import (
    EvaluationSpec,
    EvaluationView,
    Hypothesis,
    InferenceFamilies,
)
from cinoc.domain.pipeline import PipelineSpec
from cinoc.domain.run_spec import RunSpec


def _h(
    a: str = "A", b: str = "B", estimand: str = "micro", metric: str = "cer"
) -> Hypothesis:
    return Hypothesis(
        view="v", metric=metric, estimand=estimand, pair=(a, b)  # type: ignore[arg-type]
    )


def _spec(families: InferenceFamilies | None) -> RunSpec:
    view = EvaluationView(
        name="v",
        candidate_types=frozenset({ArtifactType.RAW_TEXT}),
        metric_names=("cer", "wer"),
    )
    return RunSpec(
        corpus=CorpusSpec(name="c"),
        pipelines=tuple(
            PipelineSpec(name=n, initial_inputs=(ArtifactType.IMAGE,)) for n in "AB"
        ),
        evaluation=EvaluationSpec(views=(view,), hypotheses=families),
    )


def test_a_hypothesis_is_frozen_and_forbids_unknown_fields() -> None:
    hypothesis = _h()
    with pytest.raises(ValidationError):
        hypothesis.metric = "wer"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        Hypothesis.model_validate(
            {"view": "v", "metric": "cer", "estimand": "micro", "pair": ["A", "B"],
             "x": 1}
        )
    with pytest.raises(ValidationError):
        _h(estimand="median")


def test_a_pair_compares_two_distinct_pipelines() -> None:
    with pytest.raises(ValidationError):
        _h("A", "A")


def test_the_same_comparison_is_declared_once_even_reversed() -> None:
    """Répéter (ou inverser) une comparaison gonflerait m sans un test de plus."""
    with pytest.raises(ValidationError, match="déclarée deux fois"):
        InferenceFamilies(primary=(_h("A", "B"),), secondary=(_h("B", "A"),))
    InferenceFamilies(primary=(_h("A", "B"),), secondary=(_h("A", "B", "macro"),))


def test_the_seed_is_non_negative_and_defaults_to_zero() -> None:
    assert InferenceFamilies().seed == 0
    with pytest.raises(ValidationError):
        InferenceFamilies(seed=-1)


def test_a_run_spec_refuses_a_hypothesis_it_cannot_score() -> None:
    _spec(InferenceFamilies(primary=(_h(),)))  # valide
    ailleurs = Hypothesis(
        view="ailleurs", metric="cer", estimand="micro", pair=("A", "B")
    )
    for bad, needle in (
        (ailleurs, "vue"),
        (_h(metric="mer"), "métrique"),
        (_h("A", "Z"), "pipeline"),
    ):
        with pytest.raises(CinocError, match=needle):
            _spec(InferenceFamilies(primary=(bad,)))


def test_the_yaml_form_of_the_declaration_loads_and_round_trips() -> None:
    brut = yaml.safe_load(
        """
        views:
        - name: v
          candidate_types: [raw_text]
          metric_names: [cer]
        hypotheses:
          primary:
          - {view: v, metric: cer, estimand: micro, pair: [A, B]}
          secondary: []
          seed: 5
        """
    )
    evaluation = EvaluationSpec.model_validate(brut)
    assert evaluation.hypotheses is not None
    assert evaluation.hypotheses.primary[0].pair == ("A", "B")
    assert evaluation.hypotheses.seed == 5
    again = EvaluationSpec.model_validate_json(evaluation.model_dump_json())
    assert again == evaluation
