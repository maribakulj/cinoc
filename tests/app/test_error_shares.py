"""Les parts d'erreurs d'un run (K4b, D-454) : chaque type, sa nature, son coût en
éditions ; les parts somment au taux publié ; le taux sans les conventions est celui
de ``cinoc errors rates`` ; le mode rapide, défaut, n'ajoute rien."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from cinoc.app import run
from cinoc.app.error_index import build_error_index
from cinoc.app.error_rates import RatesQuery, error_rates
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.results import dump_run_result, load_run_result
from cinoc.app.resume import ResumeStore
from cinoc.app.spec_coherence import SpecCoherenceError, check
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.analysis import ErrorSharesPayload
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.statistics import EditCounts

#: Un mot remplacé (« encloué » lu « enlevé », mot réel de la VT), un chiffre, une
#: orthographe, un texte remplacé ; une chaîne qui perd un passage, et un tiret
#: d'une autre forme (une convention).
TRUTH = {
    "d1": (
        "ils ont encloué le canon puis enlevé la ville en 1843 et les règlements du roi"
    ),
    "d2": "Zut! nous avons couru ensemble",
    "d3": "il dit - oui",
    "d4": "un cri grave",
}
READ = {
    "ocr": {
        "d1": (
            "ils ont enlevé le canon puis enlevé la ville en 1848 "
            "et les règlemens du roi"
        ),
        "d2": TRUTH["d2"],
        "d3": TRUTH["d3"],
        "d4": "un cri xy zxy",
    },
    "llm": {"d1": TRUTH["d1"], "d2": "Zut!", "d3": "il dit — oui", "d4": TRUTH["d4"]},
}
CHARACTERS = sum(len(text) for text in TRUTH.values())  # 132


def _spec(
    tmp_path: Path,
    *,
    analyses: Any = "toutes",
    risk_profile: dict[str, Any] | None = None,
    character_unit: str | None = None,
) -> RunSpec:
    documents = []
    for name, text in TRUTH.items():
        (tmp_path / f"{name}.png").write_bytes(b"")
        (tmp_path / f"{name}.gt.txt").write_text(text, encoding="utf-8")
        for label, texts in READ.items():
            (tmp_path / f"{name}.{label}.txt").write_text(texts[name], encoding="utf-8")
        documents.append(
            {
                "id": name,
                "image_uri": str(tmp_path / f"{name}.png"),
                "ground_truths": [
                    {"type": "raw_text", "uri": str(tmp_path / f"{name}.gt.txt")}
                ],
            }
        )
    view: dict[str, Any] = {
        "name": "texte",
        "candidate_types": ["raw_text"],
        "normalization_profile": "flat_text",
        "metric_names": ["cer"],
    }
    if character_unit is not None:
        view["character_unit"] = character_unit
    evaluation: dict[str, Any] = {"views": [view], "analyses": analyses}
    if risk_profile is not None:
        evaluation["risk_profile"] = risk_profile
    return RunSpec.model_validate(
        {
            "run_id": "parts",
            "corpus": {"name": "parts", "documents": documents},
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
                for label in READ
            ],
            "evaluation": evaluation,
            "adapter_kwargs": {
                f"precomputed:{label}": {"source_label": label} for label in READ
            },
        }
    )


def _registry() -> ModuleRegistry:
    registry = ModuleRegistry()
    register_default_modules(registry)
    return registry


def _run(tmp_path: Path, spec: RunSpec | None = None, **options: Any) -> RunResult:
    return run(
        spec or _spec(tmp_path, **options),
        registry=_registry(),
        code_version="t",
        paths_root=tmp_path,
    )


def _shares(result: RunResult) -> ErrorSharesPayload:
    found = [
        a.payload for a in result.analyses if isinstance(a.payload, ErrorSharesPayload)
    ]
    assert len(found) == 1
    return found[0]


def _counts(payload: ErrorSharesPayload, pipeline: str) -> dict[str, tuple[int, int]]:
    entry = next(p for p in payload.pipelines if p.pipeline == pipeline)
    return {c.error_type: (c.occurrences, c.edits) for c in entry.types}


def test_each_typed_error_is_counted_with_its_cost(tmp_path: Path) -> None:
    payload = _shares(_run(tmp_path))
    assert payload.metric == "cer"
    # ocr : un mot réel remplacé (encloué → enlevé : deux blocs, 3 éditions), un
    # chiffre (3 → 8), une orthographe (-ts → -ns), un texte remplacé (« grave » →
    # « xy zxy »).
    assert _counts(payload, "ocr") == {
        "text_replaced": (1, 6),
        "replaced_word": (2, 3),
        "digit": (1, 1),
        "old_spelling": (1, 1),
    }
    # llm : le passage perdu (« nous avons couru ensemble »), et le tiret.
    assert _counts(payload, "llm") == {"passage_lost": (1, 26), "dash": (1, 1)}
    natures = {t.error_type: t.nature for t in payload.types}
    assert natures["dash"] == "convention"
    assert natures["replaced_word"] == natures["passage_lost"] == "error"
    assert {t.error_type for t in payload.types} == set(natures)
    assert all(t.label_fr and t.label_en for t in payload.types)


def test_the_shares_add_up_exactly_to_the_published_edits(tmp_path: Path) -> None:
    result = _run(tmp_path)
    payload = _shares(result)
    for entry in payload.pipelines:
        published = [
            d.scores[0].stat
            for d in result.documents
            if d.pipeline == entry.pipeline and isinstance(d.scores[0].stat, EditCounts)
        ]
        edits = sum(s.substitutions + s.deletions + s.insertions for s in published)
        length = sum(s.reference_length for s in published)
        assert entry.documents == len(published) == len(TRUTH)
        assert (entry.edits, entry.reference_length) == (edits, length)
        assert sum(c.edits for c in entry.types) == edits  # exactement, en entiers
        assert length == CHARACTERS
        aggregate = next(
            s.value
            for p in result.pipelines
            if p.pipeline == entry.pipeline
            for s in p.operational_aggregate
            if s.metric == "cer"
        )
        assert edits / length == pytest.approx(aggregate, abs=0, rel=1e-12)


def test_the_rate_without_conventions_is_that_of_cinoc_errors_rates(
    tmp_path: Path,
) -> None:
    """Parité avec le chemin de la CLI : même index, mêmes types, même taux."""
    spec = _spec(tmp_path)
    cache = tmp_path / "cache"
    result = run(
        spec,
        registry=_registry(),
        code_version="t",
        paths_root=tmp_path,
        resume_store=ResumeStore(cache),
    )
    path = tmp_path / "parts.json"
    dump_run_result(result, path)
    build_error_index(
        path,
        spec,
        resume_dir=cache,
        registry=_registry(),
        code_version="t",
        paths_root=tmp_path,
    )
    page = error_rates(path, RatesQuery(without_natures=("convention",)))
    payload = _shares(load_run_result(path))
    natures = {t.error_type: t.nature for t in payload.types}
    for rates in page.pipelines:
        entry = next(p for p in payload.pipelines if p.pipeline == rates.pipeline)
        assert (entry.documents, entry.reference_length, entry.edits) == (
            rates.documents,
            rates.reference_length,
            rates.edits,
        )
        kept = entry.edits - sum(
            c.edits for c in entry.types if natures[c.error_type] == "convention"
        )
        assert kept == rates.kept_edits
        assert kept / entry.reference_length == rates.kept_rate
        assert {c.error_type: (c.occurrences, c.edits) for c in entry.types} == {
            t.error_type: (t.occurrences, t.edits) for t in rates.types
        }
    assert {p.pipeline: p.kept_edits for p in page.pipelines} == {"ocr": 11, "llm": 26}


def test_a_truncated_output_is_counted_against_a_declared_threshold(
    tmp_path: Path,
) -> None:
    default = _shares(_run(tmp_path))
    assert default.truncation_threshold == 0.5 and default.reference_pipeline is None
    assert {p.pipeline: p.truncated_documents for p in default.pipelines} == {
        "ocr": 0,
        "llm": 1,  # « Zut! » : 4 caractères sur 29
    }
    (tmp_path / "strict").mkdir()
    strict = _shares(
        _run(
            tmp_path / "strict",
            analyses=["error_shares"],
            risk_profile={"reference_pipeline": "ocr", "truncation_threshold": 0.1},
        )
    )
    assert strict.truncation_threshold == 0.1 and strict.reference_pipeline == "ocr"
    assert {p.pipeline: p.truncated_documents for p in strict.pipelines} == {
        "ocr": 0,
        "llm": 0,  # 4 caractères ne sont pas sous 10 % de 29
    }


def test_the_analysis_is_asked_for_by_name_or_in_detailed_mode_only(
    tmp_path: Path,
) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "c").mkdir()
    fast = _run(tmp_path, analyses=None)
    assert not any(a.payload.kind == "error_shares" for a in fast.analyses)
    named = _run(tmp_path / "a", analyses=["error_shares"])
    detailed = _run(tmp_path / "b")
    assert _shares(named) == _shares(detailed)
    # rien d'autre ne change : le mode rapide et le mode nommé ne diffèrent que de
    # l'analyse, et l'ordre déterministe des analyses est gardé.
    assert named.documents == fast.documents and named.pipelines == fast.pipelines
    assert [a for a in named.analyses if a.payload.kind != "error_shares"] == list(
        fast.analyses
    )
    kinds = [(a.view, a.payload.kind) for a in named.analyses]
    assert kinds == sorted(kinds)
    assert _run(tmp_path / "c", analyses=[]).analyses == fast.analyses


def test_a_failure_scored_as_an_empty_page_is_counted_apart(tmp_path: Path) -> None:
    """Sous ``empty_page``, l'unité en échec est publiée notée vide, mais la notation
    n'a comparé aucun texte : elle n'a pas d'occurrence, et le payload le dit."""
    spec = _spec(tmp_path)
    (tmp_path / "d3.llm.txt").unlink()
    spec = spec.model_copy(
        update={
            "evaluation": spec.evaluation.model_copy(
                update={"failure_policy": "empty_page"}
            )
        }
    )
    payload = _shares(_run(tmp_path, spec))
    llm = next(p for p in payload.pipelines if p.pipeline == "llm")
    ocr = next(p for p in payload.pipelines if p.pipeline == "ocr")
    assert (llm.documents, llm.missing_documents) == (3, 1)
    assert (ocr.documents, ocr.missing_documents) == (4, 0)
    assert llm.reference_length == CHARACTERS - len(TRUTH["d3"])
    assert sum(c.edits for c in llm.types) == llm.edits


def test_it_is_deterministic(tmp_path: Path) -> None:
    (tmp_path / "again").mkdir()
    first = _run(tmp_path)
    second = _run(tmp_path / "again")
    assert _shares(first).model_dump_json() == _shares(second).model_dump_json()


def test_a_grapheme_view_is_read_when_graphemes_are_code_points(
    tmp_path: Path,
) -> None:
    """Le défaut (graphème, D-455) lit les parts tant qu'aucun texte noté n'a de
    graphème composé : mêmes suites, mêmes comptes que les points de code."""
    default = _shares(_run(tmp_path))
    (tmp_path / "again").mkdir()
    graphemes = _run(tmp_path / "again", character_unit="grapheme")
    assert default.excluded is None and default.pipelines
    assert _shares(graphemes).model_dump_json() == default.model_dump_json()


def test_a_grapheme_view_with_a_composed_grapheme_says_why(tmp_path: Path) -> None:
    """Un graphème de plusieurs points de code : les éditions (en graphèmes) ne
    sommeraient pas avec des occurrences en points de code. La vue est exclue
    **et le payload le dit** ; en points de code, les parts reviennent."""
    spec = _spec(tmp_path)
    (tmp_path / "d4.gt.txt").write_text("un cri gravuͤ", encoding="utf-8")
    result = _run(tmp_path, spec)
    payload = _shares(result)
    assert payload.excluded == "grapheme" and payload.pipelines == ()
    assert '"excluded":"grapheme"' in payload.model_dump_json()
    spec = _spec(tmp_path, character_unit="codepoint")
    (tmp_path / "d4.gt.txt").write_text("un cri gravuͤ", encoding="utf-8")
    codepoint = _run(tmp_path, spec)
    assert _shares(codepoint).excluded is None and _shares(codepoint).pipelines


def test_a_risk_profile_needs_the_analysis_and_a_known_pipeline(
    tmp_path: Path,
) -> None:
    check(_spec(tmp_path, risk_profile={"reference_pipeline": "ocr"}))
    with pytest.raises(SpecCoherenceError, match="error_shares"):
        check(
            _spec(tmp_path, analyses=None, risk_profile={"reference_pipeline": "ocr"})
        )
    with pytest.raises(SpecCoherenceError, match="'inconnue'"):
        check(_spec(tmp_path, risk_profile={"reference_pipeline": "inconnue"}))


def test_a_run_without_the_declaration_serialises_as_before(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    assert "risk_profile" not in spec.evaluation.model_dump(mode="json")
    declared = _spec(tmp_path, risk_profile={"reference_pipeline": "ocr"})
    assert declared.evaluation.model_dump(mode="json")["risk_profile"] == {
        "reference_pipeline": "ocr",
        "truncation_threshold": 0.5,
    }
