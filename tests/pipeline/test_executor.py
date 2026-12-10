"""``PipelineExecutor`` — résolution des entrées, estampillage, annulation."""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.errors import (
    AdapterStepError,
    CinocError,
    DeadlineExceeded,
    RunCancelledError,
)
from cinoc.domain.pipeline import INITIAL_STEP_ID, PipelineSpec, PipelineStep
from cinoc.domain.usage import ResourceUsage
from cinoc.pipeline.executor import (
    UNIT_FAILURES,
    PipelineExecutor,
    PipelineStepError,
    UndeclaredOutputError,
    failure_reason,
)
from cinoc.pipeline.fingerprint import ModuleIdentity, StepDefinition
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import DocumentExecution, StepOutput, StepRecord

CODE_VERSION = "test-1.0"


def _image() -> Artifact:
    return Artifact(
        id="doc1:init:image",
        document_id="doc1",
        type=ArtifactType.IMAGE,
        uri="img://doc1.png",
    )


class _EchoModule:
    """Module de test : IMAGE → RAW_TEXT."""

    name = "fake:echo"
    version = "0.1"
    input_types = frozenset({ArtifactType.IMAGE})
    output_types = frozenset({ArtifactType.RAW_TEXT})

    def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
        return StepOutput(
            artifacts={
                ArtifactType.RAW_TEXT: Artifact(
                    id=f"{context.document_id}:{self.name}:raw_text",
                    document_id=context.document_id,
                    type=ArtifactType.RAW_TEXT,
                    uri="mem://raw",
                )
            }
        )


class _UpperModule:
    """Module de test : RAW_TEXT → CORRECTED_TEXT."""

    name = "fake:upper"
    version = "0.1"
    input_types = frozenset({ArtifactType.RAW_TEXT})
    output_types = frozenset({ArtifactType.CORRECTED_TEXT})

    def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
        return StepOutput(
            artifacts={
                ArtifactType.CORRECTED_TEXT: Artifact(
                    id=f"{context.document_id}:{self.name}:corrected",
                    document_id=context.document_id,
                    type=ArtifactType.CORRECTED_TEXT,
                    uri="mem://corrected",
                )
            }
        )


class _EmptyModule:
    """Module fautif : déclare RAW_TEXT mais ne produit rien."""

    name = "fake:empty"
    version = "0.1"
    input_types = frozenset({ArtifactType.IMAGE})
    output_types = frozenset({ArtifactType.RAW_TEXT})

    def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
        return StepOutput(artifacts={})


def _ocr_step() -> PipelineStep:
    return PipelineStep(
        id="ocr",
        kind="ocr",
        adapter_name="fake:echo",
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.RAW_TEXT,),
    )


def test_runs_single_step_and_stamps_provenance() -> None:
    spec = PipelineSpec(
        name="p1", initial_inputs=(ArtifactType.IMAGE,), steps=(_ocr_step(),)
    )
    ex = PipelineExecutor(CODE_VERSION)
    pool = ex.execute_document(
        spec, {"fake:echo": _EchoModule()}, {ArtifactType.IMAGE: _image()},
        document_id="doc1",
    )
    art = pool.artifacts[ArtifactType.RAW_TEXT]
    assert art.produced_by_step == "ocr"
    assert art.provenance is not None
    assert art.provenance.code_version == CODE_VERSION
    assert art.provenance.parameters_hash is not None


def test_two_steps_resolve_inputs_from() -> None:
    step2 = PipelineStep(
        id="llm",
        kind="post_correction",
        adapter_name="fake:upper",
        input_types=(ArtifactType.RAW_TEXT,),
        output_types=(ArtifactType.CORRECTED_TEXT,),
        inputs_from={ArtifactType.RAW_TEXT: "ocr"},
    )
    spec = PipelineSpec(
        name="p2", initial_inputs=(ArtifactType.IMAGE,), steps=(_ocr_step(), step2)
    )
    ex = PipelineExecutor(CODE_VERSION)
    pool = ex.execute_document(
        spec,
        {"fake:echo": _EchoModule(), "fake:upper": _UpperModule()},
        {ArtifactType.IMAGE: _image()},
        document_id="doc1",
    )
    assert ArtifactType.CORRECTED_TEXT in pool.artifacts


def _only_failure(execution: DocumentExecution) -> tuple[str, str | None, str]:
    """``(étape, motif, message)`` de l'unique record d'une exécution en échec :
    l'exécuteur **rend** l'échec dans le record de l'étape fautive (K3), il ne
    le lève plus."""
    assert execution.outcome == "failed"
    (record,) = execution.steps
    assert record.outcome == "failed" and not record.artifacts
    return record.step_id, record.reason, record.message or ""


def test_missing_module_fails_the_step() -> None:
    spec = PipelineSpec(
        name="p1", initial_inputs=(ArtifactType.IMAGE,), steps=(_ocr_step(),)
    )
    execution = PipelineExecutor(CODE_VERSION).execute_document(
        spec, {}, {ArtifactType.IMAGE: _image()}, document_id="doc1"
    )
    step, reason, message = _only_failure(execution)
    assert (step, reason) == ("ocr", "unsupported")
    assert "fake:echo" in message


def test_missing_input_fails_the_step() -> None:
    spec = PipelineSpec(
        name="p1", initial_inputs=(ArtifactType.IMAGE,), steps=(_ocr_step(),)
    )
    execution = PipelineExecutor(CODE_VERSION).execute_document(
        spec, {"fake:echo": _EchoModule()}, {}, document_id="doc1"
    )
    assert _only_failure(execution)[:2] == ("ocr", "unsupported")


def test_declared_output_not_produced_fails_the_step() -> None:
    bad = PipelineStep(
        id="bad",
        kind="ocr",
        adapter_name="fake:empty",
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.RAW_TEXT,),
    )
    spec = PipelineSpec(
        name="pbad", initial_inputs=(ArtifactType.IMAGE,), steps=(bad,)
    )
    execution = PipelineExecutor(CODE_VERSION).execute_document(
        spec, {"fake:empty": _EmptyModule()}, {ArtifactType.IMAGE: _image()},
        document_id="doc1",
    )
    assert _only_failure(execution)[:2] == ("bad", "unsupported")


class _LayoutOnDemand:
    """Module dont un réglage demande une mise en page (``OUTPUTS_BY_SETTING``) que
    la réponse n'a pas contenue."""

    name = "fake:layout"
    version = "0.1"
    input_types = frozenset({ArtifactType.IMAGE})
    output_types = frozenset({ArtifactType.RAW_TEXT, ArtifactType.LAYOUT})
    OUTPUTS_BY_SETTING = {"layout": ArtifactType.LAYOUT}

    def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
        return StepOutput(
            artifacts={
                ArtifactType.RAW_TEXT: Artifact(
                    id="doc1:text", document_id="doc1", type=ArtifactType.RAW_TEXT,
                    uri="text.txt",
                )
            },
        )


class _LayoutNoSetting(_LayoutOnDemand):
    """Le même module sans réglage qui le demande : la sortie déclarée manque."""

    name = "fake:nosetting"
    OUTPUTS_BY_SETTING: dict[str, ArtifactType] = {}


def _layout_run(module: object, name: str):  # type: ignore[no-untyped-def]
    step = PipelineStep(
        id="ocr",
        kind="ocr",
        adapter_name=name,
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.RAW_TEXT, ArtifactType.LAYOUT),
    )
    spec = PipelineSpec(
        name="pp", initial_inputs=(ArtifactType.IMAGE,), steps=(step,)
    )
    return PipelineExecutor(CODE_VERSION).execute_document(
        spec, {name: module}, {ArtifactType.IMAGE: _image()}, document_id="doc1"
    )


def test_a_declared_type_a_setting_asked_for_and_the_answer_lacked_is_named() -> None:
    """Clôture de la tranche 2 : un type que **le réglage** du module demandait et
    que la réponse n'a pas contenu n'est pas un échec ni une sortie partielle :
    l'étape est ``ok``, son record porte ``missing_outputs``."""
    execution = _layout_run(_LayoutOnDemand(), "fake:layout")
    (record,) = execution.steps
    assert record.outcome == "ok" and record.step_issues == ()
    assert record.missing_outputs == (ArtifactType.LAYOUT,)
    assert set(record.artifacts) == {ArtifactType.RAW_TEXT}
    assert "layout" in (record.message or "")


def test_a_declared_type_no_setting_asks_for_is_still_a_failure() -> None:
    execution = _layout_run(_LayoutNoSetting(), "fake:nosetting")
    assert _only_failure(execution)[:2] == ("ocr", "unsupported")


def test_cancellation_raises_before_step() -> None:
    spec = PipelineSpec(
        name="p1", initial_inputs=(ArtifactType.IMAGE,), steps=(_ocr_step(),)
    )
    ex = PipelineExecutor(CODE_VERSION)
    control = RunControl()
    control.trigger_cancel()
    with pytest.raises(RunCancelledError):
        ex.execute_document(
            spec, {"fake:echo": _EchoModule()}, {ArtifactType.IMAGE: _image()},
            document_id="doc1", control=control,
        )


def test_empty_code_version_rejected() -> None:
    with pytest.raises(CinocError):
        PipelineExecutor("")


def test_threads_workspace_uri_to_context(tmp_path: Path) -> None:
    captured: dict[str, str | None] = {}

    class _Capture:
        version = "1.0"
        input_types = frozenset({ArtifactType.IMAGE})
        output_types = frozenset({ArtifactType.RAW_TEXT})

        def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
            captured["workspace"] = context.workspace_uri
            return StepOutput(
                artifacts={
                    ArtifactType.RAW_TEXT: Artifact(
                        id=f"{context.document_id}:cap:raw_text",
                        document_id=context.document_id,
                        type=ArtifactType.RAW_TEXT,
                        uri="mem://x",
                    )
                }
            )

    spec = PipelineSpec(
        name="p", initial_inputs=(ArtifactType.IMAGE,), steps=(_ocr_step(),)
    )
    absent = tmp_path / "work"  # un workspace qui n'existe pas
    PipelineExecutor(CODE_VERSION).execute_document(
        spec,
        {"fake:echo": _Capture()},
        {ArtifactType.IMAGE: _image()},
        document_id="doc1",
        workspace_uri=str(absent),
    )
    # Un dossier par étape (F1) : ``<workspace du pipeline>/<id de l'étape>`` ;
    # un workspace qui n'existe pas n'est pas créé (comparé en chemins : portable).
    assert Path(str(captured["workspace"])) == absent / "ocr"
    assert not absent.exists()


class _TokenModule:
    """Module de test : IMAGE → RAW_TEXT, remonte des jetons (façon LLM)."""

    name = "fake:tokens"
    version = "0.1"
    input_types = frozenset({ArtifactType.IMAGE})
    output_types = frozenset({ArtifactType.RAW_TEXT})

    def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
        return StepOutput(
            artifacts={
                ArtifactType.RAW_TEXT: Artifact(
                    id=f"{context.document_id}:{self.name}:raw_text",
                    document_id=context.document_id,
                    type=ArtifactType.RAW_TEXT,
                    uri="mem://raw",
                )
            },
            usage=ResourceUsage(tokens_in=120, tokens_out=30),
        )


def test_usage_records_duration_and_tokens() -> None:
    step = PipelineStep(
        id="ocr",
        kind="ocr",
        adapter_name="fake:tokens",
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.RAW_TEXT,),
    )
    spec = PipelineSpec(name="p1", initial_inputs=(ArtifactType.IMAGE,), steps=(step,))
    execution = PipelineExecutor(CODE_VERSION).execute_document(
        spec, {"fake:tokens": _TokenModule()}, {ArtifactType.IMAGE: _image()},
        document_id="doc1",
    )
    # La durée est mesurée par l'exécuteur (source unique), les jetons remontent
    # du module ; les deux sont fusionnés dans le même ResourceUsage.
    assert execution.usage.duration_seconds is not None
    assert execution.usage.duration_seconds >= 0.0
    assert execution.usage.tokens_in == 120
    assert execution.usage.tokens_out == 30


def test_usage_sums_across_steps() -> None:
    step2 = PipelineStep(
        id="llm",
        kind="post_correction",
        adapter_name="fake:upper",
        input_types=(ArtifactType.RAW_TEXT,),
        output_types=(ArtifactType.CORRECTED_TEXT,),
        inputs_from={ArtifactType.RAW_TEXT: "ocr"},
    )
    step1 = PipelineStep(
        id="ocr",
        kind="ocr",
        adapter_name="fake:tokens",
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.RAW_TEXT,),
    )
    spec = PipelineSpec(
        name="p1", initial_inputs=(ArtifactType.IMAGE,), steps=(step1, step2)
    )
    execution = PipelineExecutor(CODE_VERSION).execute_document(
        spec,
        {"fake:tokens": _TokenModule(), "fake:upper": _UpperModule()},
        {ArtifactType.IMAGE: _image()},
        document_id="doc1",
    )
    # Étape sans jetons (module non-LLM) : les compteurs restent ceux de l'étape
    # LLM ; la durée cumule les deux étapes.
    assert execution.usage.tokens_in == 120
    assert execution.usage.tokens_out == 30
    assert execution.usage.duration_seconds is not None


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (AdapterStepError("le moteur a levé"), "engine"),
        # ``DeadlineExceeded`` hérite d'``AdapterStepError`` : une unité arrêtée
        # à expiration n'est pas un moteur en panne.
        (DeadlineExceeded("délai"), "cancelled"),
        (PipelineStepError("entrée introuvable"), "unsupported"),
        (UndeclaredOutputError("type non déclaré"), "undeclared_output_type"),
    ],
)
def test_failure_reason_is_read_on_the_error_class(
    error: CinocError, reason: str
) -> None:
    assert isinstance(error, UNIT_FAILURES)
    assert failure_reason(error) == reason


def test_an_interrupted_step_has_its_own_reason() -> None:
    assert failure_reason(RunCancelledError("stop")) == "step_cancelled"


def test_run_cancellation_is_not_a_unit_failure() -> None:
    # L'annulation arrête le run entier : elle n'est jamais l'issue d'une unité.
    assert not isinstance(RunCancelledError("stop"), UNIT_FAILURES)


def _record(**changes: object) -> StepRecord:
    """Un record d'étape minimal, à modifier."""
    fields: dict[str, object] = {
        "step_id": "ocr",
        "outcome": "ok",
        "definition": StepDefinition.of(_ocr_step(), ModuleIdentity("0.1")),
        "lookup_key": "k",
        "produced_in": ("run", 0),
    }
    fields.update(changes)
    return StepRecord(**fields)  # type: ignore[arg-type]


def test_step_record_outcome_invariants() -> None:
    """Les invariants d'une issue vivent dans le record de l'étape : un échec porte
    son motif et lui seul, ne publie rien ; l'issue suit les issues déclarées."""
    failed = _record(outcome="failed", reason="engine", message="boom")
    assert (failed.outcome, failed.reason) == ("failed", "engine")
    assert failed.message == "boom"
    assert dict(failed.artifacts) == {}
    execution = DocumentExecution(steps=(failed,))
    assert (execution.outcome, execution.reason) == ("failed", "engine")
    assert execution.message == "boom"
    assert dict(execution.artifacts) == {}
    assert DocumentExecution().outcome == "ok"
    with pytest.raises(ValueError, match="motif"):
        _record(outcome="failed")
    with pytest.raises(ValueError, match="motif"):
        _record(reason="engine")
    with pytest.raises(ValueError, match="ne publie rien"):
        _record(
            outcome="failed",
            reason="engine",
            artifacts={ArtifactType.IMAGE: _image()},
        )
    with pytest.raises(ValueError, match="ne suit pas"):
        _record(outcome="ok", step_issues=("truncated",))
    assert _record(outcome="partial", step_issues=("partial", "truncated")).outcome == (
        "partial"
    )


class _OtherEchoModule(_EchoModule):
    """Second OCR : même type de sortie que ``_EchoModule``, autre contenu."""

    name = "fake:echo2"

    def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
        return StepOutput(
            artifacts={
                ArtifactType.RAW_TEXT: Artifact(
                    id=f"{context.document_id}:{self.name}:raw_text",
                    document_id=context.document_id,
                    type=ArtifactType.RAW_TEXT,
                    uri="mem://raw2",
                )
            },
            usage=ResourceUsage(tokens_in=7, tokens_out=3),
        )


def _two_ocr_execution() -> DocumentExecution:
    spec = PipelineSpec(
        name="p1",
        initial_inputs=(ArtifactType.IMAGE,),
        steps=(
            PipelineStep(
                id="ocr1",
                kind="ocr",
                adapter_name="fake:tokens",
                input_types=(ArtifactType.IMAGE,),
                output_types=(ArtifactType.RAW_TEXT,),
            ),
            PipelineStep(
                id="ocr2",
                kind="ocr",
                adapter_name="fake:echo2",
                input_types=(ArtifactType.IMAGE,),
                output_types=(ArtifactType.RAW_TEXT,),
            ),
        ),
    )
    return PipelineExecutor(CODE_VERSION).execute_document(
        spec,
        {"fake:tokens": _TokenModule(), "fake:echo2": _OtherEchoModule()},
        {ArtifactType.IMAGE: _image()},
        document_id="doc1",
    )


def test_two_steps_of_the_same_type_both_stay_observable() -> None:
    """Le défaut d'origine : deux étapes de même type s'écrasaient dans le pool,
    seul objet rendu. ``by_step`` les garde toutes deux, dans l'ordre."""
    execution = _two_ocr_execution()

    # Une suite de records, un par étape : les entrées initiales ne sont pas une
    # étape et n'ont pas de record.
    assert list(execution.by_step) == ["ocr1", "ocr2"]
    assert INITIAL_STEP_ID not in execution.by_step
    assert execution.by_step["ocr1"][ArtifactType.RAW_TEXT].uri == "mem://raw"
    assert execution.by_step["ocr2"][ArtifactType.RAW_TEXT].uri == "mem://raw2"
    # Le pool se **déduit** : dernier artefact par type, dans l'ordre des records.
    assert execution.artifacts[ArtifactType.RAW_TEXT].uri == "mem://raw2"


def test_usage_is_kept_per_step_and_the_total_derives_from_it() -> None:
    execution = _two_ocr_execution()

    usage = {record.step_id: record.usage for record in execution.steps}
    assert list(usage) == ["ocr1", "ocr2"]
    assert usage["ocr1"].tokens_in == 120
    assert usage["ocr2"].tokens_in == 7
    assert execution.usage.tokens_in == 127
    assert execution.usage.tokens_out == 33
    durations = [u.duration_seconds for u in usage.values()]
    assert all(d is not None for d in durations)
    assert execution.usage.duration_seconds == pytest.approx(
        sum(d for d in durations if d is not None)
    )


class _CutModule(_EchoModule):
    """Comme ``_EchoModule``, mais sa sortie est coupée (plafond de jetons)."""

    name = "fake:cut"

    def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
        output = super().execute(inputs, params, context, control)
        return StepOutput(artifacts=output.artifacts, truncation="plafond atteint")


def test_a_cut_step_marks_the_unit_truncated_and_keeps_its_output() -> None:
    """P5e 2 : la coupure est une issue d'unité, produite ici, pas au rapport.

    L'unité **garde** ses sorties (une sortie coupée est une sortie réelle, qui
    sera notée) et le message nomme l'étape — c'est ce qu'il faut pour savoir
    laquelle relever.
    """
    step = PipelineStep(
        id="vlm",
        kind="ocr",
        adapter_name="fake:cut",
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.RAW_TEXT,),
    )
    spec = PipelineSpec(name="p", initial_inputs=(ArtifactType.IMAGE,), steps=(step,))
    execution = PipelineExecutor(CODE_VERSION).execute_document(
        spec, {"fake:cut": _CutModule()}, {ArtifactType.IMAGE: _image()},
        document_id="doc1",
    )
    assert execution.outcome == "truncated"
    assert execution.reason is None
    assert execution.message == "étape 'vlm' : plafond atteint"
    assert ArtifactType.RAW_TEXT in execution.artifacts


def test_a_complete_run_stays_ok() -> None:
    spec = PipelineSpec(
        name="p1", initial_inputs=(ArtifactType.IMAGE,), steps=(_ocr_step(),)
    )
    execution = PipelineExecutor(CODE_VERSION).execute_document(
        spec, {"fake:echo": _EchoModule()}, {ArtifactType.IMAGE: _image()},
        document_id="doc1",
    )
    assert (execution.outcome, execution.message) == ("ok", None)


class _PrepModule:
    """Module de test : IMAGE → IMAGE (une page « préparée »)."""

    name = "fake:prep"
    version = "0.1"
    input_types = frozenset({ArtifactType.IMAGE})
    output_types = frozenset({ArtifactType.IMAGE})

    def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
        return StepOutput(
            artifacts={
                ArtifactType.IMAGE: Artifact(
                    id=f"{context.document_id}:prep:image",
                    document_id=context.document_id,
                    type=ArtifactType.IMAGE,
                    uri="img://prepared.png",
                )
            }
        )


class _SeenImage:
    """IMAGE → RAW_TEXT, et garde l'URI de l'image reçue."""

    name = "fake:seen"
    version = "0.1"
    input_types = frozenset({ArtifactType.IMAGE})
    output_types = frozenset({ArtifactType.RAW_TEXT})

    def __init__(self) -> None:
        self.seen: str | None = None

    def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
        self.seen = inputs[ArtifactType.IMAGE].uri
        return _EchoModule().execute(inputs, params, context, control)


def _prep_then_read(source: str | None) -> str | None:
    prep = PipelineStep(
        id="prep",
        kind="preprocess",
        adapter_name="fake:prep",
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.IMAGE,),
    )
    read = PipelineStep(
        id="ocr",
        kind="ocr",
        adapter_name="fake:seen",
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.RAW_TEXT,),
        inputs_from={} if source is None else {ArtifactType.IMAGE: source},
    )
    spec = PipelineSpec(
        name="p", initial_inputs=(ArtifactType.IMAGE,), steps=(prep, read)
    )
    seen = _SeenImage()
    PipelineExecutor(CODE_VERSION).execute_document(
        spec,
        {"fake:prep": _PrepModule(), "fake:seen": seen},
        {ArtifactType.IMAGE: _image()},
        document_id="doc1",
    )
    return seen.seen


def test_initial_named_explicitly_reads_the_original_input() -> None:
    """``__initial__`` désigne les entrées initiales, pas la dernière version du
    type (D-404, F2) : une ablation qui le nomme reçoit bien l'original."""
    assert _prep_then_read(INITIAL_STEP_ID) == "img://doc1.png"
    assert _prep_then_read("prep") == "img://prepared.png"
    # Sans source nommée : la dernière version du type, comme avant.
    assert _prep_then_read(None) == "img://prepared.png"


def test_source_step_names_the_initial_inputs_when_declared() -> None:
    """La lecture déclarative suit l'exécuteur : ``__initial__`` reste
    ``__initial__``, même après une étape qui produit le même type."""
    prep = PipelineStep(
        id="prep",
        kind="preprocess",
        adapter_name="fake:prep",
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.IMAGE,),
    )
    read = PipelineStep(
        id="ocr",
        kind="ocr",
        adapter_name="fake:seen",
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.RAW_TEXT,),
        inputs_from={ArtifactType.IMAGE: INITIAL_STEP_ID},
    )
    spec = PipelineSpec(
        name="p", initial_inputs=(ArtifactType.IMAGE,), steps=(prep, read)
    )
    assert spec.source_step("ocr", ArtifactType.IMAGE) == INITIAL_STEP_ID
