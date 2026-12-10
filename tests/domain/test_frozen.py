"""Ce qu'une spec validée porte ne change plus (D-404, F5).

``frozen=True`` interdit de réassigner un champ ; ces tests vérifient qu'on ne
peut pas non plus modifier le dictionnaire qu'il contient — réglages d'étape,
sources d'entrée, ``adapter_kwargs`` et métadonnées, d'où l'identité du run dérive.
"""

from __future__ import annotations

import copy
import pickle

import pytest

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.evaluation import EvaluationSpec
from cinoc.domain.frozen import FrozenDict
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec


def _spec() -> RunSpec:
    step = PipelineStep(
        id="ocr",
        kind="ocr",
        adapter_name="x:ocr",
        params={"psm": 6},
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.RAW_TEXT,),
        inputs_from={ArtifactType.IMAGE: "__initial__"},
    )
    return RunSpec(
        corpus=CorpusSpec(name="c"),
        pipelines=(
            PipelineSpec(
                name="p", initial_inputs=(ArtifactType.IMAGE,), steps=(step,)
            ),
        ),
        evaluation=EvaluationSpec(),
        adapter_kwargs={"x:ocr": {"lang": "fra"}},
        metadata={"campagne": "a"},
    )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda s: s.pipelines[0].steps[0].params.__setitem__("psm", 3),
        lambda s: s.pipelines[0].steps[0].params.update(psm=3),
        lambda s: s.pipelines[0].steps[0].inputs_from.pop(ArtifactType.IMAGE),
        lambda s: s.adapter_kwargs["x:ocr"].__setitem__("lang", "deu"),
        lambda s: s.adapter_kwargs.__setitem__("y:ocr", {}),
        lambda s: s.metadata.clear(),
    ],
)
def test_a_validated_spec_cannot_be_changed_in_place(mutate) -> None:  # noqa: ANN001
    spec = _spec()
    before = spec.model_dump_json()
    with pytest.raises(TypeError, match="figé"):
        mutate(spec)
    assert spec.model_dump_json() == before


def test_a_frozen_spec_serialises_copies_and_pickles_as_before() -> None:
    spec = _spec()
    assert RunSpec.model_validate_json(spec.model_dump_json()) == spec
    assert pickle.loads(pickle.dumps(spec)) == spec
    assert copy.deepcopy(spec) == spec
    assert spec.model_dump()["adapter_kwargs"] == {"x:ocr": {"lang": "fra"}}
    assert isinstance(spec.adapter_kwargs["x:ocr"], FrozenDict)


def test_the_defaults_are_frozen_too() -> None:
    step = PipelineStep(id="s", kind="ocr", adapter_name="x:ocr")
    with pytest.raises(TypeError):
        step.params["psm"] = 3
