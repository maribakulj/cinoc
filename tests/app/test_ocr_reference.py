"""Une sortie d'OCR désignée comme référence (D-438) : ses textes relus au cache,
sa provenance au corpus, et les deux pièges — se noter soi-même, partir de soi."""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.app import run
from cinoc.app.demo import demo_run_spec, write_demo_corpus
from cinoc.app.evaluation_views import REFERENCE_VIEW, plan_evaluation
from cinoc.app.loader import dump_corpus_spec, load_corpus_spec
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.ocr_reference import (
    REFERENCE_PIPELINE_KEY,
    OcrReference,
    OcrReferenceError,
    designate_reference,
    reference_notes,
)
from cinoc.app.resume import ResumeStore
from cinoc.app.run_case import check_run
from cinoc.app.spec_coherence import SpecCoherenceError
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec


def _registry() -> ModuleRegistry:
    registry = ModuleRegistry()
    register_default_modules(registry)
    return registry


@pytest.fixture
def done(tmp_path: Path) -> tuple[Path, RunSpec]:
    """Le run de démonstration, exécuté, avec son cache."""
    (tmp_path / "demo").mkdir()
    spec = demo_run_spec(write_demo_corpus(tmp_path / "demo"))
    run(
        spec,
        registry=_registry(),
        code_version="t",
        paths_root=tmp_path / "demo",
        resume_store=ResumeStore(tmp_path / "cache"),
    )
    return tmp_path, spec


def _designate(root: Path, spec: RunSpec, name: str) -> OcrReference:
    dest = root / "demo" / "reference"
    return designate_reference(
        spec,
        name,
        dest,
        resume_dir=root / "cache",
        registry=_registry(),
        code_version="t",
        paths_root=root / "demo",
    )


def _against(spec: RunSpec, corpus: CorpusSpec, *pipelines: PipelineSpec) -> RunSpec:
    plan = plan_evaluation(pipelines, corpus)
    return spec.model_copy(
        update={
            "corpus": corpus,
            "pipelines": pipelines,
            "evaluation": plan.evaluation,
        }
    )


def _corrected(pipeline: PipelineSpec) -> PipelineSpec:
    """La même chaîne, un correcteur derrière."""
    step = PipelineStep(
        id="correction",
        kind="correction",
        adapter_name="ollama:x",
        input_types=(ArtifactType.RAW_TEXT,),
        output_types=(ArtifactType.CORRECTED_TEXT,),
    )
    return pipeline.model_copy(
        update={"name": "corrigee", "steps": (*pipeline.steps, step)}
    )


def test_the_outputs_of_a_chain_become_a_labelled_reference(
    done: tuple[Path, RunSpec],
) -> None:
    root, spec = done
    reference, other = spec.pipelines[0], spec.pipelines[1]
    made = _designate(root, spec, reference.name)
    assert made.without_reference == ()
    assert made.corpus.metadata[REFERENCE_PIPELINE_KEY] == reference.name
    for before, after in zip(spec.corpus.documents, made.corpus.documents, strict=True):
        # La vérité manuelle reste : les deux vues se lisent côte à côte.
        assert after.gt_for(ArtifactType.RAW_TEXT) == before.gt_for(
            ArtifactType.RAW_TEXT
        )
        assert after.gt_for(ArtifactType.REFERENCE_TEXT) is not None
    # Relu depuis son YAML, le corpus garde sa provenance et se note.
    written = dump_corpus_spec(made.corpus, root / "demo" / "reference.yaml")
    corpus = load_corpus_spec(written)
    assert corpus.metadata == made.corpus.metadata
    result = run(
        _against(spec, corpus, other), registry=_registry(), code_version="t"
    )
    views = {p.view for p in result.pipelines}
    assert views >= {"texte", REFERENCE_VIEW}


def test_an_unknown_chain_is_refused_by_name(done: tuple[Path, RunSpec]) -> None:
    root, spec = done
    with pytest.raises(OcrReferenceError, match="absente"):
        _designate(root, spec, "absente")


def test_the_reference_chain_is_not_scored_against_itself(
    done: tuple[Path, RunSpec],
) -> None:
    root, spec = done
    reference = spec.pipelines[0]
    corpus = _designate(root, spec, reference.name).corpus
    # Renommée, c'est la même chaîne : zéro par construction.
    renamed = reference.model_copy(update={"name": "autre_nom"})
    with pytest.raises(SpecCoherenceError, match="zéro d'écart par construction"):
        check_run(_against(spec, corpus, renamed), _registry())


def test_a_chain_built_on_the_reference_is_announced(
    done: tuple[Path, RunSpec],
) -> None:
    root, spec = done
    reference, other = spec.pipelines[0], spec.pipelines[1]
    corpus = _designate(root, spec, reference.name).corpus
    against = _against(spec, corpus, _corrected(reference), other)
    (note,) = reference_notes(against)
    assert "'corrigee'" in note and "part de la référence OCR" in note


def test_without_a_reference_view_nothing_is_refused(
    done: tuple[Path, RunSpec],
) -> None:
    root, spec = done
    corpus = _designate(root, spec, spec.pipelines[0].name).corpus
    check_run(spec.model_copy(update={"corpus": corpus}), _registry())
