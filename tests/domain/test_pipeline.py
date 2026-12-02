from __future__ import annotations

import typing

import pytest

from cinoc.domain import (
    INITIAL_STEP_ID,
    ArtifactType,
    PipelineMode,
    PipelineSpec,
    PipelineStep,
)
from cinoc.domain.errors import CinocError


def test_pipeline_mode_values():
    """Les quatre modes d'une étape LLM/VLM.

    ``refine`` (D-236) est le seul dont l'entrée **et** la sortie sont du texte
    corrigé : c'est lui qui rend une chaîne de correcteurs exprimable.
    """
    assert set(typing.get_args(PipelineMode)) == {
        "text_only",
        "text_and_image",
        "zero_shot",
        "refine",
    }


def test_reserved_step_id_rejected():
    with pytest.raises(CinocError):
        PipelineStep(id=INITIAL_STEP_ID, kind="ocr", adapter_name="t")


def test_bad_step_id_rejected():
    with pytest.raises(CinocError):
        PipelineStep(id="bad id", kind="ocr", adapter_name="t")


def test_spec_step_lookup():
    step = PipelineStep(
        id="ocr", kind="ocr", adapter_name="t",
        output_types=(ArtifactType.RAW_TEXT,),
    )
    spec = PipelineSpec(name="p", steps=(step,))
    assert spec.step_by_id("ocr") is step
    assert spec.step_by_id("x") is None


def test_source_step_names_the_step_whose_artifact_a_step_reads() -> None:
    """L'entrée **déclarée** d'une étape, lue sur la spec seule (A11) : la source
    nommée par ``inputs_from``, sinon l'étape la plus récente qui déclare le type,
    sinon les entrées initiales."""
    from cinoc.domain.artifacts import ArtifactType as T
    from cinoc.domain.pipeline import INITIAL_STEP_ID, PipelineSpec, PipelineStep

    def step(step_id: str, i: T, o: T, **wiring: str) -> PipelineStep:
        return PipelineStep(
            id=step_id, kind="x", adapter_name="x:y", input_types=(i,),
            output_types=(o,), inputs_from={T(k): v for k, v in wiring.items()},
        )

    spec = PipelineSpec(
        name="p",
        initial_inputs=(T.IMAGE,),
        steps=(
            step("ocr", T.IMAGE, T.RAW_TEXT),
            step("corr", T.RAW_TEXT, T.CORRECTED_TEXT),
            step("refine", T.CORRECTED_TEXT, T.CORRECTED_TEXT),
            step("again", T.RAW_TEXT, T.CORRECTED_TEXT, raw_text="ocr"),
        ),
    )
    assert spec.source_step("ocr", T.IMAGE) == INITIAL_STEP_ID
    assert spec.source_step("corr", T.RAW_TEXT) == "ocr"
    assert spec.source_step("refine", T.CORRECTED_TEXT) == "corr"
    assert spec.source_step("again", T.RAW_TEXT) == "ocr"  # nommée
    with pytest.raises(KeyError):
        spec.source_step("absente", T.RAW_TEXT)
