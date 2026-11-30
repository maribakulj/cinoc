"""Critère de P5f 3 : un run cloud rejoué **hors ligne** depuis ses sidecars
donne les mêmes métriques.

Run 1 : huit pipelines distants (Mistral OCR, Azure DI, Google Vision, les
quatre VLM en zero-shot, une chaîne Mistral OCR → OpenAI), deux pages, servis
par cassette (``tests/adapters/_native_fakes.py`` : seul le transport est faux).
Le run garde ses sorties dans un dossier d'artefacts (``--resume-dir``).

Run 2 : **plus de réseau ni de SDK**. Chaque texte est reconstruit depuis le seul
sidecar ``NATIVE_JSON`` du run 1, par la fonction de conversion de l'adaptateur
qui l'a produit — ``_completion_from_*`` et les extracteurs, pas une copie —,
puis noté par ``precomputed``. Les métriques sont égales au run 1, page coupée
comprise : sous la politique ``empty_page`` (R6, ``CONTRATS.md`` § 2.1 e), une
unité ``truncated`` est notée sur sa sortie réelle — par défaut, elle n'est pas
notée et sa statistique est gardée à part.

Le sidecar traverse aussi le reste du run : ``by_step``, le puits d'artefacts
(lisible avant le nettoyage du workspace), le cache de reprise (persisté puis
rechargé) ; il n'entre pas dans le ``RunResult``.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from cinoc.adapters.llm.anthropic import _completion_from_message
from cinoc.adapters.llm.mistral import _completion_from_chat as mistral_completion
from cinoc.adapters.llm.ollama import _completion_from_chat as ollama_completion
from cinoc.adapters.llm.openai import _completion_from_chat as openai_completion
from cinoc.adapters.ocr.azure_di import _extract_text as azure_text
from cinoc.adapters.ocr.google_vision import _extract_text as google_text
from cinoc.adapters.ocr.mistral_ocr import _text_from_response
from cinoc.app import run
from cinoc.app.modules.registry import ModuleRegistry, register_default_modules
from cinoc.app.orchestrator import PipelineOutputs
from cinoc.app.recipe_queue import RecipeEntry, plan_recipe_run
from cinoc.app.resume import ResumeStore
from cinoc.domain.artifacts import ArtifactType, latest_by_type
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run import RunManifest
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.result import RunResult
from tests.adapters._native_fakes import (
    SECRET,
    cut_network,
    install_fake_http,
    install_fake_sdks,
    set_keys,
    wire,
)

_DOCS = ("folio_a", "folio_b")
_GT = (
    "Le Petit Journal, 12 mars 1894. — On annonce de Boulogne-sur-Mer "
    "qu'une partie de la falaise s'est effondrée hier soir, emportant "
    "deux maisons."
)

def _ocr(kind: str, **params: str) -> RecipeEntry:
    return RecipeEntry(
        recipe="ocr_simple", choices={"ocr": kind}, params={"ocr": params}
    )


def _vlm(kind: str, model: str) -> RecipeEntry:
    return RecipeEntry(
        recipe="vlm_seul", choices={"vlm": kind}, params={"vlm": {"model": model}}
    )


_ENTRIES = (
    _ocr("mistral_ocr", model="m"),
    _ocr("azure_di"),
    _ocr("google_vision"),
    _vlm("openai", "gpt-4o-mini"),
    _vlm("anthropic", "claude-haiku-4-5"),
    _vlm("mistral", "pixtral-12b"),
    _vlm("ollama", "qwen2.5vl:3b"),
    RecipeEntry(
        recipe="ocr_puis_llm",
        choices={"ocr": "mistral_ocr", "correction": "openai"},
        params={"ocr": {"model": "m"}, "correction": {"model": "gpt-4o-mini"}},
    ),
)

#: Réponses dans l'ordre où le run séquentiel les demande (pipeline × page ×
#: étape) : la chaîne, dernière, rappelle Mistral OCR puis OpenAI. Les pages
#: ``folio_b`` des VLM sont **coupées** au plafond de jetons.
_QUEUES: dict[str, tuple[tuple[str, str], ...]] = {
    "mistral_ocr": (("ocr", "folio_a"), ("ocr", "folio_b")) * 2,
    "azure_di": (("ocr", "folio_a"), ("ocr", "folio_b")),
    "google_vision": (("ocr", "folio_a"), ("ocr", "folio_b")),
    "openai": (("llm", "stop"), ("llm", "length"), ("llm", "stop"), ("llm", "stop")),
    "anthropic": (("llm", "end_turn"), ("llm", "max_tokens")),
    "mistral": (("llm", "stop"), ("llm", "length")),
    "ollama": (("llm", "stop"), ("llm", "length")),
}

#: Le sidecar → le texte, **par la fonction de l'adaptateur** qui l'a produit.
_READ: dict[str, Callable[[Any], str]] = {
    "mistral_ocr": _text_from_response,
    "azure_di": azure_text,
    "google_vision": google_text,
    "openai": lambda native: openai_completion(native).text,
    "anthropic": lambda native: _completion_from_message(native).text,
    "mistral": lambda native: mistral_completion(native).text,
    "ollama": lambda native: ollama_completion(native, "qwen2.5vl:3b").text,
}


def _queues() -> dict[str, Callable[[], dict[str, Any]]]:
    def serve(provider: str) -> Callable[[], dict[str, Any]]:
        file: Iterator[tuple[str, str]] = iter(_QUEUES[provider])

        def nxt() -> dict[str, Any]:
            family, scenario = next(file)
            return wire(family, provider, scenario)

        return nxt

    return {provider: serve(provider) for provider in _QUEUES}


def _corpus(folder: Path) -> CorpusSpec:
    folder.mkdir(parents=True, exist_ok=True)
    documents = []
    for doc in _DOCS:
        image = folder / f"{doc}.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\n" + doc.encode())
        gt = folder / f"{doc}.gt.txt"
        gt.write_text(_GT, encoding="utf-8")
        documents.append(
            DocumentRef(
                id=doc,
                image_uri=str(image),
                ground_truths=(
                    GroundTruthRef(type=ArtifactType.RAW_TEXT, uri=str(gt)),
                ),
            )
        )
    return CorpusSpec(name="petit-journal", documents=tuple(documents))


def _registry() -> ModuleRegistry:
    registry = ModuleRegistry()
    register_default_modules(registry)
    return registry


class _Run1:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        set_keys(monkeypatch)
        queues = _queues()
        install_fake_sdks(monkeypatch, queues)
        install_fake_http(monkeypatch, queues)
        self.archive = tmp_path / "archive"
        planned = plan_recipe_run(_corpus(tmp_path / "corpus"), _ENTRIES, run_id="s8")
        # R6 : une page coupée n'est notée que sous ``empty_page`` ; le rejeu
        # (``precomputed``, jamais coupé) la note, lui, sur son texte entier.
        self.spec = planned.model_copy(
            update={
                "evaluation": planned.evaluation.model_copy(
                    update={"failure_policy": "empty_page"}
                )
            }
        )
        self.sidecars_in_sink: dict[tuple[str, str, str], bytes] = {}
        self.result = run(
            self.spec,
            registry=_registry(),
            code_version="1.0",
            max_workers=1,
            resume_store=ResumeStore(self.archive),
            # Un run neuf dans une archive neuve : toutes les unités s'exécutent
            # (les deux pipelines qui partagent l'OCR Mistral rappellent Mistral).
            mode="fresh",
            artifact_sink=self._sink,
        )

    def _sink(self, outputs: PipelineOutputs, _manifest: RunManifest) -> None:
        """Un puits lit le sidecar **avant** le nettoyage du workspace."""
        for pipeline, per_document in outputs.items():
            for document, by_step in per_document.items():
                for step, produits in by_step.items():
                    native = produits.get(ArtifactType.NATIVE_JSON)
                    if native is not None:
                        self.sidecars_in_sink[(pipeline, document, step)] = Path(
                            native.uri or ""
                        ).read_bytes()

    def archived_steps(self, pipeline: PipelineSpec, doc: DocumentRef) -> list[Any]:
        """Les records d'étape de ``pipeline`` pour ``doc`` : un fichier par
        record dans l'archive, retrouvés par leur définition, leurs fichiers
        nommés où l'archive est maintenant. Un record appartient à **un**
        pipeline (son nom est dans la clé) mais ne le dit pas : deux pipelines
        d'une étape de même définition y ont chacun le leur, et tous sont rendus."""
        wanted = {step.id: step.model_dump(mode="json") for step in pipeline.steps}
        found: list[Any] = []
        for path in sorted((self.archive / "records").glob("*.json")):
            record = json.loads(path.read_bytes())
            if record["definition"]["step"] != wanted.get(record["step_id"]):
                continue
            documents = {a["document_id"] for a in record["artifacts"].values()}
            if doc.id not in documents:
                continue
            for artifact in record["artifacts"].values():
                if artifact.get("uri") and not Path(artifact["uri"]).is_absolute():
                    artifact["uri"] = str(self.archive / artifact["uri"])
            found.append(record)
        return found


@pytest.fixture
def run1(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Run1:
    return _Run1(tmp_path, monkeypatch)


def _replay_offline(run1: _Run1, folder: Path) -> RunSpec:
    """Run 2 : textes reconstruits des seuls sidecars, notés par ``precomputed``."""
    corpus = _corpus(folder)
    pipelines: list[PipelineSpec] = []
    kwargs: dict[str, dict[str, str | int | float | bool]] = {}
    for index, pipeline in enumerate(run1.spec.pipelines):
        label = f"r{index}"
        last = pipeline.steps[-1]
        kind = last.adapter_name.split(":", 1)[0]
        for doc in run1.spec.corpus.documents:
            # Une étape de même définition dans deux pipelines a deux records
            # (un par pipeline) : sur la même page, la même réponse.
            (texte,) = {
                _READ[kind](
                    json.loads(Path(e["artifacts"]["native_json"]["uri"]).read_bytes())
                )
                for e in run1.archived_steps(pipeline, doc)
                if e["step_id"] == last.id
            }
            (folder / f"{doc.id}.{label}.txt").write_text(
                texte, encoding="utf-8", newline="\n"
            )
        name = f"precomputed:{label}"
        kwargs[name] = {"source_label": label}
        pipelines.append(
            PipelineSpec(
                name=pipeline.name,
                initial_inputs=(ArtifactType.IMAGE,),
                steps=(
                    PipelineStep(
                        id="replay",
                        kind="ocr",
                        adapter_name=name,
                        input_types=(ArtifactType.IMAGE,),
                        output_types=(ArtifactType.RAW_TEXT,),
                    ),
                ),
            )
        )
    return RunSpec(
        corpus=corpus,
        pipelines=tuple(pipelines),
        evaluation=run1.spec.evaluation,
        adapter_kwargs=kwargs,
    )


#: L'axe « validité » (et la statistique gardée à part d'une sortie coupée, avec
#: la couverture qui la compte) décrit l'**exécution** de l'unité, pas la
#: mesure : le rejeu est une autre exécution (``precomputed``, jamais coupée),
#: où une unité tronquée du run 1 est ``ok``. Valeurs, statistiques et autres
#: axes, eux, doivent être identiques.
_EXECUTION_AXES = {"validity", "stat_partielle"}


def _scores(result: RunResult) -> dict[str, Any]:
    return {
        "aggregates": {
            (p.pipeline, p.view): [
                s.model_dump(exclude={"coverage"})
                for s in result.principal_aggregate(p)
            ]
            for p in result.pipelines
        },
        "documents": {
            (d.pipeline, d.view, d.document_id): [
                s.model_dump(exclude=_EXECUTION_AXES) for s in d.scores
            ]
            for d in result.documents
        },
        "cross_engine": [s.model_dump() for s in result.cross_engine],
    }


def test_a_cloud_run_replayed_offline_from_its_sidecars_gives_the_same_metrics(
    run1: _Run1, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cut_network(monkeypatch)
    replay = _replay_offline(run1, tmp_path / "replay")
    result2 = run(replay, registry=_registry(), code_version="1.0", max_workers=1)

    assert _scores(result2) == _scores(run1.result)
    # Pas un accord par vacuité : des scores réels, différents d'un moteur à
    # l'autre, et les pages coupées sont notées (2/2) sur leur sortie réelle.
    cer = {
        p.pipeline: next(
            s for s in run1.result.principal_aggregate(p) if s.metric == "cer"
        )
        for p in run1.result.pipelines
    }
    assert len(cer) == 8 and all(s.value is not None for s in cer.values())
    assert len({round(s.value or 0, 6) for s in cer.values()}) > 3
    assert {s.support for s in cer.values()} == {2}
    assert [u.outcome for u in run1.result.usage].count("truncated") == 4


def test_the_sidecar_lives_in_the_artifacts_dir_and_nowhere_in_the_run_result(
    run1: _Run1,
) -> None:
    manifest = run1.result.manifest
    # K4 : le dossier est un cache, le manifeste ne le désigne plus comme archive.
    assert "artifacts_dir" not in type(manifest).model_fields
    # Chaque étape de chaque pipeline a son sidecar archivé : un record par étape,
    # dont le blob (adressé par son contenu) contient la réponse native.
    for pipeline in run1.spec.pipelines:
        for doc in run1.spec.corpus.documents:
            archived = run1.archived_steps(pipeline, doc)
            assert {e["step_id"] for e in archived} == {s.id for s in pipeline.steps}
            for entry in archived:
                sidecar = Path(entry["artifacts"]["native_json"]["uri"])
                assert sidecar.is_file() and sidecar.parent.name == "blobs"
    dumped = run1.result.model_dump_json()
    assert "native_json" not in dumped
    assert "analyzeResult" not in dumped and "fullTextAnnotation" not in dumped
    for path in run1.archive.rglob("*"):
        if path.is_file():
            assert SECRET not in path.read_text("utf-8", "replace"), path
    assert SECRET not in dumped


def test_the_sidecar_travels_through_by_step_and_the_artifact_sink(run1: _Run1) -> None:
    """La chaîne garde la réponse de **chaque** étape ; le puits les lit toutes,
    et ce qu'il lit est ce que l'archive a gardé."""
    chaine = run1.spec.pipelines[-1]
    for doc in run1.spec.corpus.documents:
        for step in ("ocr", "correction"):
            lu = run1.sidecars_in_sink[(chaine.name, doc.id, step)]
            # L'OCR de la chaîne a **son** record, à côté de celui du pipeline de
            # même OCR (un record par pipeline).
            gardes = {
                Path(e["artifacts"]["native_json"]["uri"]).read_bytes()
                for e in run1.archived_steps(chaine, doc)
                if e["step_id"] == step
            }
            assert lu in gardes
    assert len(run1.sidecars_in_sink) == 18


def test_the_resume_cache_reloads_the_sidecar_without_any_call(
    run1: _Run1, monkeypatch: pytest.MonkeyPatch
) -> None:
    cut_network(monkeypatch)
    captured: dict[tuple[str, str], Any] = {}

    def sink(outputs: PipelineOutputs, _manifest: RunManifest) -> None:
        for pipeline, per_document in outputs.items():
            for document, by_step in per_document.items():
                captured[(pipeline, document)] = by_step

    result = run(
        run1.spec,
        registry=_registry(),
        code_version="1.0",
        max_workers=1,
        resume_store=ResumeStore(run1.archive),
        mode="resume",
        artifact_sink=sink,
    )
    assert _scores(result) == _scores(run1.result)
    for (pipeline, document), by_step in captured.items():
        native = latest_by_type(by_step)[ArtifactType.NATIVE_JSON]
        assert native.uri is not None and Path(native.uri).is_relative_to(run1.archive)
        assert (pipeline, document, native.produced_by_step) in run1.sidecars_in_sink


def test_a_missing_sidecar_file_re_executes_the_unit(
    run1: _Run1, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le cache ne rend pas une unité à qui manque sa réponse native : elle est
    incomplète, donc ré-exécutée (ici : refusée, le réseau est coupé)."""
    pipeline, doc = run1.spec.pipelines[0], run1.spec.corpus.documents[0]
    entries = [e for e in run1.archived_steps(pipeline, doc) if e["step_id"] == "ocr"]
    assert len(entries) == 2  # le record du pipeline et celui de la chaîne
    for entry in entries:  # un même contenu n'a qu'un blob (B3 : mutualisés)
        Path(entry["artifacts"]["native_json"]["uri"]).unlink(missing_ok=True)
    cut_network(monkeypatch)
    result = run(
        run1.spec,
        registry=_registry(),
        code_version="1.0",
        max_workers=1,
        resume_store=ResumeStore(run1.archive),
        mode="resume",
    )
    outcomes = {(u.pipeline, u.document_id): u.outcome for u in result.usage}
    assert outcomes[(pipeline.name, doc.id)] == "failed"
    # Chaque pipeline a son record (le nom du pipeline est dans la clé) : on a
    # retiré le sidecar de celui du pipeline et de celui de la chaîne Mistral OCR
    # → OpenAI, qui rejoue le même OCR sur la même page.
    failed = {unit for unit, outcome in outcomes.items() if outcome == "failed"}
    assert failed == {
        (pipeline.name, doc.id),
        (run1.spec.pipelines[-1].name, doc.id),
    }
