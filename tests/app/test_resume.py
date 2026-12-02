"""Reprise d'exécution : cache par empreinte, invalidation, usage restauré."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cinoc.app.modules.registry import ModuleRegistry
from cinoc.app.orchestrator import OrchestrationError, run
from cinoc.app.resume import CACHE_FORMAT, ResumeStore
from cinoc.domain.artifacts import Artifact, ArtifactType, compute_content_hash
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec
from cinoc.pipeline.types import StepOutput


class _CountingOCR:
    """Moteur factice : écrit un texte fixe et compte ses exécutions."""

    name = "counting:eng"
    version = "1.0"
    input_types = frozenset({ArtifactType.IMAGE})
    output_types = frozenset({ArtifactType.RAW_TEXT})

    def __init__(self, calls: list[str]) -> None:
        self._calls = calls

    def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
        self._calls.append(context.document_id)
        path = Path(context.workspace_uri) / f"{context.document_id}.txt"
        path.write_text("abcd", encoding="utf-8")
        return StepOutput(
            artifacts={
                ArtifactType.RAW_TEXT: Artifact(
                    id=f"{context.document_id}:counting:raw_text",
                    document_id=context.document_id,
                    type=ArtifactType.RAW_TEXT,
                    uri=str(path),
                    content_hash=compute_content_hash(b"abcd"),
                )
            }
        )


def _spec(tmp_path: Path) -> RunSpec:
    image = tmp_path / "d1.png"
    image.write_bytes(b"\x89PNG fake")
    gt = tmp_path / "d1.gt.txt"
    gt.write_text("abcd", encoding="utf-8")
    corpus = CorpusSpec(
        name="c",
        documents=(
            DocumentRef(
                id="d1",
                image_uri=str(image),
                ground_truths=(
                    GroundTruthRef(type=ArtifactType.RAW_TEXT, uri=str(gt)),
                ),
            ),
        ),
    )
    pipeline = PipelineSpec(
        name="p",
        initial_inputs=(ArtifactType.IMAGE,),
        steps=(
            PipelineStep(
                id="ocr",
                kind="ocr",
                adapter_name="counting:eng",
                input_types=(ArtifactType.IMAGE,),
                output_types=(ArtifactType.RAW_TEXT,),
            ),
        ),
    )
    view = EvaluationView(
        name="text",
        candidate_types=frozenset({ArtifactType.RAW_TEXT}),
        metric_names=("cer",),
    )
    return RunSpec(
        corpus=corpus,
        pipelines=(pipeline,),
        evaluation=EvaluationSpec(views=(view,)),
        run_id="resume-test",
    )


def _registry(calls: list[str]) -> ModuleRegistry:
    registry = ModuleRegistry()
    registry.register_builder("counting", lambda kwargs: _CountingOCR(calls))
    return registry


def test_second_run_executes_nothing_and_scores_identically(tmp_path: Path) -> None:
    calls: list[str] = []
    store = ResumeStore(tmp_path / "cache")
    spec = _spec(tmp_path)
    first = run(
        spec,
        registry=_registry(calls),
        code_version="1.0",
        resume_store=store,
        mode="resume",
    )
    assert calls == ["d1"]
    second = run(
        spec,
        registry=_registry(calls),
        code_version="1.0",
        resume_store=store,
        mode="resume",
    )
    assert calls == ["d1"]  # zéro ré-exécution
    cer = {
        (p.pipeline, s.metric): s.value
        for p in second.pipelines
        for s in second.principal_aggregate(p)
    }
    assert cer[("p", "cer")] == 0.0
    # Le coût d'origine est publié à part, attribué à son run (K4/A12) ; la
    # relecture, elle, n'engage rien (pas un coût de cache mensonger).
    assert second.usage[0].historical_usage[0].usage.duration_seconds == (
        first.usage[0].usage.duration_seconds
    )
    assert second.usage[0].usage.duration_seconds is None


def test_code_version_change_keeps_the_cache(tmp_path: Path) -> None:
    """La version du paquet n'est plus dans la clé (S9) : une correction de
    métrique ne rejoue aucune inférence."""
    calls: list[str] = []
    store = ResumeStore(tmp_path / "cache")
    spec = _spec(tmp_path)
    run(
        spec,
        registry=_registry(calls),
        code_version="1.0",
        resume_store=store,
        mode="resume",
    )
    run(
        spec,
        registry=_registry(calls),
        code_version="2.0",
        resume_store=store,
        mode="resume",
    )
    assert calls == ["d1"]


def test_module_version_change_invalidates_cache(tmp_path: Path) -> None:
    calls: list[str] = []
    store = ResumeStore(tmp_path / "cache")
    spec = _spec(tmp_path)
    run(
        spec,
        registry=_registry(calls),
        code_version="1.0",
        resume_store=store,
        mode="resume",
    )
    bumped = ModuleRegistry()
    bumped.register_builder(
        "counting",
        lambda kwargs: type("_Bumped", (_CountingOCR,), {"version": "1.1"})(calls),
    )
    run(spec, registry=bumped, code_version="1.0", resume_store=store, mode="resume")
    assert calls == ["d1", "d1"]  # module relevé → ré-exécution


def test_image_content_change_invalidates_cache(tmp_path: Path) -> None:
    """Les octets de l'image entrent dans la clé de l'étape qui la lit : une page
    remplacée par une autre est ré-exécutée (la clé est par étape, et l'image
    consommée y compte par son ``content_hash``)."""
    calls: list[str] = []
    store = ResumeStore(tmp_path / "cache")
    spec = _spec(tmp_path)
    document = spec.corpus.documents[0]
    run(spec, registry=_registry(calls), code_version="1.0", resume_store=store,
        mode="resume")
    run(spec, registry=_registry(calls), code_version="1.0", resume_store=store,
        mode="resume")
    assert calls == ["d1"]
    Path(str(document.image_uri)).write_bytes(b"\x89PNG autre contenu")
    run(spec, registry=_registry(calls), code_version="1.0", resume_store=store,
        mode="resume")
    assert calls == ["d1", "d1"]


def test_corrupted_entry_falls_back_to_execution(tmp_path: Path) -> None:
    calls: list[str] = []
    store = ResumeStore(tmp_path / "cache")
    spec = _spec(tmp_path)
    run(
        spec,
        registry=_registry(calls),
        code_version="1.0",
        resume_store=store,
        mode="resume",
    )
    for record in (tmp_path / "cache" / "records").glob("*.json"):
        record.write_text("{corrompu", encoding="utf-8")
    run(
        spec,
        registry=_registry(calls),
        code_version="1.0",
        resume_store=store,
        mode="resume",
    )
    assert calls == ["d1", "d1"]


class _CutOCR(_CountingOCR):
    """Comme ``_CountingOCR``, mais sa sortie est coupée (plafond de jetons)."""

    def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
        output = super().execute(inputs, params, context, control)
        return StepOutput(artifacts=output.artifacts, truncation="plafond atteint")


def test_a_truncated_unit_is_reloaded_as_truncated(tmp_path: Path) -> None:
    """Une coupure se reproduirait à l'identique : on ne la rejoue pas (elle se
    repayerait), mais la reprise ne doit pas la rendre « complète » pour autant."""
    calls: list[str] = []
    registry = ModuleRegistry()
    registry.register_builder("counting", lambda kwargs: _CutOCR(calls))
    store = ResumeStore(tmp_path / "cache")
    spec = _spec(tmp_path)
    first = run(
        spec, registry=registry, code_version="1.0", resume_store=store, mode="resume"
    )
    second = run(
        spec, registry=registry, code_version="1.0", resume_store=store, mode="resume"
    )
    assert calls == ["d1"]
    for result in (first, second):
        (unit,) = result.usage
        assert unit.outcome == "truncated"
        assert unit.message == "étape 'ocr' : plafond atteint"


# --------------------------------------------------------------------------- #
# Le mode se dit, il ne se déduit pas (K3, § 2.2)
# --------------------------------------------------------------------------- #


def test_an_unknown_mode_is_refused_before_anything_runs(tmp_path: Path) -> None:
    calls: list[str] = []
    with pytest.raises(OrchestrationError, match="mode 'rejouer' inconnu"):
        run(
            _spec(tmp_path),
            registry=_registry(calls),
            code_version="1.0",
            mode="rejouer",  # type: ignore[arg-type]
        )
    assert calls == []


@pytest.mark.parametrize("repetition", [-1, 1.5, "0", True, None])
def test_a_repetition_id_is_a_non_negative_integer(
    tmp_path: Path, repetition: object
) -> None:
    with pytest.raises(OrchestrationError, match="repetition_id"):
        run(
            _spec(tmp_path),
            registry=_registry([]),
            code_version="1.0",
            repetition_id=repetition,  # type: ignore[arg-type]
        )


def test_a_cache_is_written_by_a_fresh_run_and_never_read(tmp_path: Path) -> None:
    """``fresh`` écrit le cache (un record par étape) et ne le lit jamais ; la même
    clé reste, le record est remplacé."""
    calls: list[str] = []
    store = ResumeStore(tmp_path / "cache")
    spec = _spec(tmp_path)
    for _ in range(2):
        run(spec, registry=_registry(calls), code_version="1.0",
            resume_store=store, mode="fresh")
    assert calls == ["d1", "d1"]
    assert len(list((store.base_dir / "records").glob("*.json"))) == 1


def test_a_rescore_never_writes_into_the_archive(tmp_path: Path) -> None:
    calls: list[str] = []
    store = ResumeStore(tmp_path / "cache")
    spec = _spec(tmp_path)
    run(spec, registry=_registry(calls), code_version="1.0", resume_store=store,
        mode="resume")
    before = sorted(p.name for p in store.base_dir.rglob("*") if p.is_file())
    run(spec, registry=_registry(calls), code_version="1.0", resume_store=store,
        mode="rescore")
    assert sorted(p.name for p in store.base_dir.rglob("*") if p.is_file()) == before
    assert calls == ["d1"]


def test_a_record_survives_with_no_temporary_file_left(tmp_path: Path) -> None:
    """P14 : le record est écrit sous un nom temporaire puis renommé ; le run fini
    n'en laisse aucun."""
    store = ResumeStore(tmp_path / "cache")
    run(_spec(tmp_path), registry=_registry([]), code_version="1.0",
        resume_store=store, mode="resume")
    assert not [p for p in store.base_dir.rglob("*.tmp")]


class _CrlfOCR(_CountingOCR):
    """Écrit son texte en mode texte sous Windows (``\\n`` → ``\\r\\n``) mais
    déclare le haché des octets **sans** retour chariot : le fichier et la
    déclaration divergent, comme les adaptateurs qui font ``write_text``."""

    def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
        self._calls.append(context.document_id)
        path = Path(context.workspace_uri) / f"{context.document_id}.txt"
        path.write_bytes(b"ab\r\ncd")
        return StepOutput(
            artifacts={
                ArtifactType.RAW_TEXT: Artifact(
                    id=f"{context.document_id}:crlf:raw_text",
                    document_id=context.document_id,
                    type=ArtifactType.RAW_TEXT,
                    uri=str(path),
                    content_hash=compute_content_hash(b"ab\ncd"),
                )
            }
        )


class _Next:
    """Étape aval : compte ses exécutions."""

    name = "next:x"
    version = "1.0"
    input_types = frozenset({ArtifactType.RAW_TEXT})
    output_types = frozenset({ArtifactType.CORRECTED_TEXT})

    def __init__(self, calls: list[str]) -> None:
        self._calls = calls

    def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
        self._calls.append(context.document_id)
        path = Path(context.workspace_uri) / f"{context.document_id}.next.txt"
        path.write_bytes(b"abcd")
        return StepOutput(
            artifacts={
                ArtifactType.CORRECTED_TEXT: Artifact(
                    id=f"{context.document_id}:next:corrected_text",
                    document_id=context.document_id,
                    type=ArtifactType.CORRECTED_TEXT,
                    uri=str(path),
                    content_hash=compute_content_hash(b"abcd"),
                )
            }
        )


def test_the_cache_refuses_an_artifact_whose_declared_hash_is_not_its_bytes(
    tmp_path: Path,
) -> None:
    """Un module qui écrit en mode texte sous Windows (``\\n`` → ``\\r\\n``) déclare
    l'empreinte d'octets qu'il n'a pas écrits : l'exécuteur **refuse** l'artefact
    (``ArtifactIntegrityError``), avec ou sans cache, l'étape est en échec —
    jamais un repli silencieux qui ferait diverger la clé de l'étape aval entre
    l'exécution et la relecture."""
    calls_a: list[str] = []
    calls_b: list[str] = []
    registry = ModuleRegistry()
    registry.register_builder("counting", lambda kwargs: _CrlfOCR(calls_a))
    registry.register_builder("next", lambda kwargs: _Next(calls_b))
    spec = _spec(tmp_path)
    (pipeline,) = spec.pipelines
    after = PipelineStep(
        id="after",
        kind="correction",
        adapter_name="next:x",
        input_types=(ArtifactType.RAW_TEXT,),
        output_types=(ArtifactType.CORRECTED_TEXT,),
    )
    spec = spec.model_copy(
        update={
            "pipelines": (
                pipeline.model_copy(update={"steps": (*pipeline.steps, after)}),
            )
        }
    )
    store = ResumeStore(tmp_path / "cache")
    result = run(spec, registry=registry, code_version="1.0", resume_store=store,
                 mode="fresh", max_workers=1)
    (unit,) = result.usage
    assert unit.outcome == "failed" and unit.reason == "engine"
    assert "empreinte déclarée" in (unit.message or "")
    assert calls_b == []  # l'aval n'est pas atteinte
    (record,) = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in (store.base_dir / "records").glob("*.json")
    ]
    assert record["outcome"] == "failed" and record["artifacts"] == {}
    # Clôture de la tranche 2 : l'intégrité ne dépend pas du cache, la même spec
    # donne la même issue sans archive.
    sans = run(spec, registry=registry, code_version="1.0", max_workers=1)
    assert (sans.usage[0].outcome, sans.usage[0].reason) == ("failed", "engine")


# --- Windows : un fichier que quelqu'un d'autre a ouvert ne se remplace pas ----


def _refusing_replace(
    monkeypatch: pytest.MonkeyPatch, name: str, *, times: int, then_writes: bytes = b""
) -> list[int]:
    """``os.replace`` qui refuse (``PermissionError``, comme Windows devant un
    fichier ouvert) ``times`` fois les remplacements dont la cible s'appelle
    ``name``. ``then_writes`` : l'autre processus pose alors lui-même la cible."""
    import os

    real = os.replace
    refused: list[int] = []

    def replace(src: object, dst: object, *a: object, **k: object) -> None:
        if Path(os.fspath(dst)).name == name and len(refused) < times:  # type: ignore[arg-type]
            refused.append(1)
            if then_writes:
                Path(os.fspath(dst)).write_bytes(then_writes)  # type: ignore[arg-type]
            raise PermissionError(5, "Accès refusé", str(dst))
        real(src, dst, *a, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr("cinoc.app.resume.time.sleep", lambda _s: None)
    return refused


def test_a_marker_written_by_another_process_is_read_not_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deux ouvertures d'un dossier neuf : celle qui perd la course voit son
    ``os.replace`` refusé (Windows, ``cache.json`` ouvert par l'autre) alors que
    le marqueur est posé — elle le relit au lieu d'échouer."""
    monkeypatch.setattr("cinoc.app.resume._WINDOWS", True)
    marker = json.dumps({"format": CACHE_FORMAT}).encode()
    refused = _refusing_replace(
        monkeypatch, "cache.json", times=99, then_writes=marker
    )
    store = ResumeStore(tmp_path / "cache")
    assert refused and json.loads((store.base_dir / "cache.json").read_bytes()) == {
        "format": CACHE_FORMAT
    }
    assert not [p for p in store.base_dir.glob(".*.tmp")]


@pytest.mark.parametrize("windows", [True, False])
def test_a_record_replaced_while_open_is_retried_on_windows_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows: bool
) -> None:
    """Sous Windows le remplacement d'un record qu'un lecteur tient ouvert est
    réessayé un court instant ; ailleurs un refus d'accès est une vraie erreur
    (l'écriture est dégradée, le run continue)."""
    from cinoc.pipeline.types import StepRecord

    monkeypatch.setattr("cinoc.app.resume._WINDOWS", windows)
    store = ResumeStore(tmp_path / "cache")
    record = StepRecord(
        step_id="s",
        outcome="failed",
        reason="engine",
        message="x",
        definition=_definition(),
        lookup_key="k" * 8,
        produced_in=("r", 0),
    )
    refused = _refusing_replace(monkeypatch, f"{record.lookup_key}.json", times=2)
    store.commit(record)
    assert len(refused) == (2 if windows else 1)
    assert (store.lookup(record.lookup_key) is not None) is windows


def _definition():  # type: ignore[no-untyped-def]
    from cinoc.domain.pipeline import PipelineStep
    from cinoc.pipeline.fingerprint import ModuleIdentity, StepDefinition

    step = PipelineStep(
        id="s",
        kind="ocr",
        adapter_name="m",
        input_types=(ArtifactType.IMAGE,),
        output_types=(ArtifactType.RAW_TEXT,),
    )
    return StepDefinition.of(step, ModuleIdentity(version="1"))
