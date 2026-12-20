"""D-452 : les sondes de fidélité déclarées par le corpus (``probes:``), vérifiées
au chargement, lues par ``rewrite_rate`` au run."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from cinoc.app import run
from cinoc.app.loader import RunSpecError, dump_corpus_spec, load_run_spec
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.spec_coherence import SpecCoherenceError, check
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.result import RunResult

TRUTH = {
    "d1": "il donneroit ponr tout",
    "d2": "avoit dit qu'il avoit tout",
    "d3": "rien ici",
}
PROBES = {
    "d1": [
        {"form": "donneroit", "kind": "old_spelling"},
        {"form": "ponr", "kind": "misprint", "note": "image : p-o-n-r"},
    ],
    "d2": [{"form": "avoit", "kind": "old_spelling"}],
}
READ = {
    "copie": TRUTH,
    "reecrit": {
        "d1": "il donnerait pour tout",
        "d2": "avoit dit qu'il avait tout",
        "d3": "rien ici",
    },
}


def _spec(
    tmp_path: Path,
    *,
    probes: dict[str, list[dict[str, Any]]] = PROBES,
    views: list[dict[str, Any]] | None = None,
    truth: dict[str, str] = TRUTH,
    read: dict[str, dict[str, str]] = READ,
) -> RunSpec:
    documents = []
    for name, text in truth.items():
        (tmp_path / f"{name}.png").write_bytes(b"")
        (tmp_path / f"{name}.gt.txt").write_text(text, encoding="utf-8")
        for label, texts in read.items():
            (tmp_path / f"{name}.{label}.txt").write_text(texts[name], encoding="utf-8")
        document: dict[str, Any] = {
            "id": name,
            "image_uri": str(tmp_path / f"{name}.png"),
            "ground_truths": [
                {"type": "raw_text", "uri": str(tmp_path / f"{name}.gt.txt")}
            ],
        }
        if name in probes:
            document["probes"] = probes[name]
        documents.append(document)
    return RunSpec.model_validate(
        {
            "run_id": "essai",
            "corpus": {"name": "essai", "documents": documents},
            "pipelines": [
                {
                    "name": label,
                    "initial_inputs": ["image"],
                    "steps": [
                        {
                            "id": "ocr",
                            "kind": "recognition",
                            "adapter_name": f"precomputed:{label}",
                            "input_types": ["image"],
                            "output_types": ["raw_text"],
                            "inputs_from": {"image": "__initial__"},
                        }
                    ],
                }
                for label in read
            ],
            "evaluation": {
                "views": views
                or [
                    {
                        "name": "texte",
                        "candidate_types": ["raw_text"],
                        "normalization_profile": "flat_text",
                        "metric_names": ["cer", "rewrite_rate"],
                    }
                ]
            },
            "adapter_kwargs": {
                f"precomputed:{label}": {"source_label": label} for label in read
            },
        }
    )


def _run(spec: RunSpec, tmp_path: Path) -> RunResult:
    registry = ModuleRegistry()
    register_default_modules(registry)
    return run(spec, registry=registry, code_version="t", paths_root=tmp_path)


def _rewrite(result: RunResult, pipeline: str) -> tuple[int, int, float | None]:
    entry = next(p for p in result.pipelines if p.pipeline == pipeline)
    score = next(
        s for s in result.principal_aggregate(entry) if s.metric == "rewrite_rate"
    )
    return score.stat.count, score.stat.total, score.value  # type: ignore[union-attr]


def test_the_run_counts_rewritten_probe_occurrences(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    check(spec)
    result = _run(spec, tmp_path)
    # ``copie`` reproduit la vérité terrain ; ``reecrit`` modernise ``donneroit``,
    # corrige ``ponr`` et archaïse à rebours une des deux occurrences de ``avoit``.
    assert _rewrite(result, "copie") == (0, 4, 0.0)
    assert _rewrite(result, "reecrit") == (3, 4, 0.75)


def test_a_document_without_probe_is_outside_the_expected(tmp_path: Path) -> None:
    result = _run(_spec(tmp_path), tmp_path)
    by_document = {
        d.document_id: next(s for s in d.scores if s.metric == "rewrite_rate")
        for d in result.documents
        if d.pipeline == "copie"
    }
    assert by_document["d3"].applicability == "level_absent"
    assert by_document["d1"].applicability == "applicable"


def test_the_probe_is_read_through_the_profile_of_the_view(tmp_path: Path) -> None:
    # ``minimal`` replie ſ→s des deux côtés : la sonde ``ſe`` se cherche sous sa
    # forme repliée, et une sortie qui écrit ``se`` ne la réécrit pas.
    spec = _spec(
        tmp_path,
        probes={"s1": [{"form": "ſe", "kind": "old_spelling"}]},
        truth={"s1": "il ſe tait"},
        read={"A": {"s1": "il se tait"}, "B": {"s1": "il sa tait"}},
        views=[
            {
                "name": "texte",
                "candidate_types": ["raw_text"],
                "normalization_profile": "minimal",
                "metric_names": ["rewrite_rate"],
            }
        ],
    )
    check(spec)
    result = _run(spec, tmp_path)
    assert _rewrite(result, "A") == (0, 1, 0.0)
    assert _rewrite(result, "B") == (1, 1, 1.0)


def test_a_probe_absent_from_the_ground_truth_is_refused(tmp_path: Path) -> None:
    spec = _spec(
        tmp_path, probes={"d1": [{"form": "constitutition", "kind": "misprint"}]}
    )
    with pytest.raises(SpecCoherenceError) as caught:
        check(spec)
    assert "d1" in str(caught.value)
    assert "constitutition" in str(caught.value)


def test_loading_refuses_an_absent_probe_and_an_unknown_kind(tmp_path: Path) -> None:
    path = tmp_path / "run.yaml"
    bad_form = _spec(tmp_path, probes={"d1": [{"form": "zzz", "kind": "misprint"}]})
    path.write_text(
        yaml.safe_dump(bad_form.model_dump(mode="json")), encoding="utf-8"
    )
    with pytest.raises(RunSpecError, match="d1.*zzz"):
        load_run_spec(path)
    with pytest.raises(Exception, match="kind"):
        _spec(tmp_path, probes={"d1": [{"form": "ponr", "kind": "typo"}]})
    good = _spec(tmp_path)
    path.write_text(yaml.safe_dump(good.model_dump(mode="json")), encoding="utf-8")
    loaded = load_run_spec(path)
    assert [p.form for p in loaded.corpus.documents[0].probes] == ["donneroit", "ponr"]


def test_probes_are_not_checked_when_no_view_asks_for_the_metric(
    tmp_path: Path,
) -> None:
    spec = _spec(
        tmp_path,
        probes={"d1": [{"form": "zzz", "kind": "misprint"}]},
        views=[
            {
                "name": "texte",
                "candidate_types": ["raw_text"],
                "metric_names": ["cer"],
            }
        ],
    )
    check(spec)  # sondes inutilisées : rien à confronter


def test_a_corpus_written_back_keeps_its_probes(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    target = dump_corpus_spec(spec.corpus, tmp_path / "corpus.yaml")
    written = yaml.safe_load(target.read_text(encoding="utf-8"))["corpus"]
    first = written["documents"][0]
    assert first["probes"][1] == {
        "form": "ponr",
        "kind": "misprint",
        "note": "image : p-o-n-r",
    }
    assert "probes" not in written["documents"][2]
