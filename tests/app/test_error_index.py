"""L'index des erreurs : il range les éditions d'une statistique publiée, et ne
la contredit jamais (G2), à chaque construction la même (G3) — D-406."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from cinoc.adapters.storage.error_index_store import ErrorIndexStore
from cinoc.app import error_index, run
from cinoc.app._indexed_unit import _line_of
from cinoc.app.demo import demo_run_spec, write_demo_corpus
from cinoc.app.error_index import ErrorIndexError, build_error_index, index_path_for
from cinoc.app.error_search import (
    OccurrenceQuery,
    group_occurrences,
    search_occurrences,
)
from cinoc.app.error_types import load_error_types
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.results import dump_run_result, load_run_result
from cinoc.app.resume import ResumeStore
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation import protocol
from cinoc.evaluation.occurrences import line_starts, occurrences
from cinoc.evaluation.statistics import EditCounts


def _registry() -> ModuleRegistry:
    registry = ModuleRegistry()
    register_default_modules(registry)
    return registry


@pytest.fixture
def demo(tmp_path: Path) -> tuple[Path, RunSpec]:
    """Un run de démonstration, son cache et son ``RunResult`` sur le disque."""
    spec = demo_run_spec(write_demo_corpus(tmp_path))
    result = run(
        spec,
        registry=_registry(),
        code_version="t",
        paths_root=tmp_path,
        resume_store=ResumeStore(tmp_path / "cache"),
    )
    dump_run_result(result, tmp_path / "demo.json")
    return tmp_path, spec


def _build(root: Path, spec: RunSpec) -> str:
    return build_error_index(
        root / "demo.json",
        spec,
        resume_dir=root / "cache",
        registry=_registry(),
        code_version="t",
        paths_root=root,
    ).fingerprint


def test_the_index_falls_back_exactly_on_the_published_counts(
    demo: tuple[Path, RunSpec],
) -> None:
    root, spec = demo
    first = _build(root, spec)
    assert _build(root, spec) == first  # G3
    result = load_run_result(root / "demo.json")
    published = {
        (d.view, d.pipeline, d.document_id): s.stat
        for d in result.documents
        for s in d.scores
        if s.metric == "cer" and isinstance(s.stat, EditCounts)
    }
    units = ErrorIndexStore(index_path_for(root / "demo.json")).units()
    assert {(u.view, u.pipeline, u.document) for u in units} == set(published)
    with sqlite3.connect(index_path_for(root / "demo.json")) as connection:
        sums = connection.execute(
            "SELECT view, pipeline, document, SUM(substitutions), SUM(deletions), "
            "SUM(insertions) FROM occurrences GROUP BY view, pipeline, document"
        ).fetchall()
    for view, pipeline, document, s, d, i in sums:
        stat = published[(view, pipeline, document)]
        assert (s, d, i) == (stat.substitutions, stat.deletions, stat.insertions)


def test_an_index_that_would_contradict_the_run_is_refused(
    demo: tuple[Path, RunSpec],
) -> None:
    """Un ``RunResult`` dont une statistique ne correspond pas au cache : la
    construction échoue, et aucun index n'est écrit."""
    root, spec = demo
    path = root / "demo.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    stat = next(
        score["stat"]
        for document in data["documents"]
        for score in document["scores"]
        if score["metric"] == "cer" and (score.get("stat") or {}).get("substitutions")
    )
    # Même distance, donc même CER : seule la ventilation (S, D) change.
    stat["substitutions"] -= 1
    stat["deletions"] += 1
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ErrorIndexError, match="contredirait le banc"):
        _build(root, spec)
    assert not index_path_for(root / "demo.json").exists()


def test_search_and_group_name_their_provenance(demo: tuple[Path, RunSpec]) -> None:
    root, spec = demo
    _build(root, spec)
    page = search_occurrences(
        root / "demo.json", OccurrenceQuery(view="texte", order="edits", limit=2)
    )
    assert page.run_id == "demo" and page.total >= 2 and page.next_offset == 2
    for row in page.rows:
        assert (row.view, row.metric) == ("texte", "cer")
        assert row.pipeline and row.document
    groups = group_occurrences(
        root / "demo.json", OccurrenceQuery(view="texte"), "confusion"
    )
    assert sum(g.occurrences for g in groups.rows) == page.total
    assert set(groups.rows[0].key) == {"reference", "hypothesis"}
    found = search_occurrences(
        root / "demo.json", OccurrenceQuery(view="texte", contains="ſ")
    )
    assert found.rows and all(
        "ſ" in r.reference or "ſ" in r.hypothesis for r in found.rows
    )


def test_a_missing_index_or_an_unknown_name_is_refused(
    demo: tuple[Path, RunSpec],
) -> None:
    root, spec = demo
    with pytest.raises(ErrorIndexError, match="cinoc errors build"):
        search_occurrences(root / "demo.json", OccurrenceQuery())
    _build(root, spec)
    with pytest.raises(ErrorIndexError, match="'textes'"):
        search_occurrences(root / "demo.json", OccurrenceQuery(view="textes"))
    with pytest.raises(ErrorIndexError, match="absent"):
        search_occurrences(root / "demo.json", OccurrenceQuery(pipelines=("x",)))


def test_reading_the_index_cannot_write_it(demo: tuple[Path, RunSpec]) -> None:
    root, spec = demo
    _build(root, spec)
    store = ErrorIndexStore(index_path_for(root / "demo.json"))
    connection = store.connect()  # la connexion de lecture
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        connection.execute("DELETE FROM occurrences")
    connection.close()


def test_tolerated_differences_are_apart_and_never_counted(
    demo: tuple[Path, RunSpec],
) -> None:
    """G4 : sous le profil `medieval_french`, « ss » lu « ſſ » est replié — il
    est rangé à part, avec la règle qui le replie, et n'entre dans aucun
    compte ; sous `flat_text`, la même lecture est une occurrence comptée."""
    root, spec = demo
    _build(root, spec)
    path = root / "demo.json"
    folded = search_occurrences(path, OccurrenceQuery(tolerated=True))
    assert folded.tolerated and folded.rows
    assert all(r.rule and r.rule.startswith("profil ") for r in folded.rows)
    pair = OccurrenceQuery(reference="ss", hypothesis="ſſ")
    counted = search_occurrences(path, pair)
    assert {r.view for r in counted.rows} == {"texte"}
    assert all(r.rule is None for r in counted.rows)
    medieval = search_occurrences(
        path,
        OccurrenceQuery(
            view="francais_medieval", reference="ss", hypothesis="ſſ", tolerated=True
        ),
    )
    assert medieval.total == 1
    # Les comptes de l'index ne lisent que les occurrences comptées.
    with sqlite3.connect(index_path_for(path)) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert {"occurrences", "tolerated"} <= tables


def test_each_occurrence_has_its_line_when_the_profile_keeps_lines(
    demo: tuple[Path, RunSpec],
) -> None:
    root, spec = demo
    _build(root, spec)
    units = ErrorIndexStore(index_path_for(root / "demo.json")).units()
    located = {(u.view, u.pipeline, u.document) for u in units if u.lines_located}
    rows = search_occurrences(root / "demo.json", OccurrenceQuery(limit=500)).rows
    for row in rows:
        known = (row.view, row.pipeline, row.document) in located
        assert (row.line is not None) == known
        assert row.line is None or row.line >= 1


def test_an_index_of_another_result_is_not_read(demo: tuple[Path, RunSpec]) -> None:
    """D-418 : le fichier du run remplacé, l'ancien index répondait encore, sous le
    nom du nouveau."""
    root, spec = demo
    _build(root, spec)
    path = root / "demo.json"
    result = load_run_result(path)
    other = result.manifest.model_copy(update={"run_id": "autre"})
    dump_run_result(result.model_copy(update={"manifest": other}), path)
    with pytest.raises(ErrorIndexError, match="décrit un autre résultat"):
        search_occurrences(path, OccurrenceQuery())
    dump_run_result(result, path)  # le même résultat, réécrit : l'index est le sien
    assert search_occurrences(path, OccurrenceQuery()).total


def test_an_index_of_other_error_types_is_not_read(
    demo: tuple[Path, RunSpec], monkeypatch: pytest.MonkeyPatch
) -> None:
    root, spec = demo
    _build(root, spec)
    changed = load_error_types().model_copy(update={"digest": "autre"})
    monkeypatch.setattr(error_index, "load_error_types", lambda: changed)
    with pytest.raises(ErrorIndexError, match="types d'erreurs ont changé"):
        search_occurrences(root / "demo.json", OccurrenceQuery())


def test_a_ground_truth_corrected_since_the_run_is_refused(
    tmp_path: Path,
) -> None:
    """D-418 : « c » corrigé en « d » là où le moteur a lu « x » donne les mêmes
    comptes ; l'index montrait une référence que le run n'a jamais notée."""
    corpus = write_demo_corpus(tmp_path)
    truth = tmp_path / "folio_001.gt.txt"
    truth.write_text("abc\ndef", encoding="utf-8")
    for engine in ("tesseract", "pero"):
        (tmp_path / f"folio_001.{engine}.txt").write_text("abx\ndef", encoding="utf-8")
    spec = demo_run_spec(corpus)
    result = run(
        spec,
        registry=_registry(),
        code_version="t",
        paths_root=tmp_path,
        resume_store=ResumeStore(tmp_path / "cache"),
    )
    dump_run_result(result, tmp_path / "demo.json")
    _build(tmp_path, spec)
    index_path_for(tmp_path / "demo.json").unlink()
    truth.write_text("abd\ndef", encoding="utf-8")
    with pytest.raises(ErrorIndexError, match="ne retrouve pas"):
        _build(tmp_path, demo_run_spec(corpus))
    assert not index_path_for(tmp_path / "demo.json").exists()


@pytest.mark.parametrize(
    ("reference", "hypothesis", "line"),
    [
        ("abc\ndef\nghi", "abc\nghi", 2),  # la ligne perdue, pas celle d'avant
        ("abc\ndef\nghi", "abc\ndef", 3),
        ("abc\ndef\nghi", "def\nghi", 1),
        ("abc\ndef", "abc def", 1),  # le saut seul : la ligne qu'il ferme
        ("abc\ndef", "abc\nxef", 2),
    ],
)
def test_a_lost_line_is_at_its_own_line(
    reference: str, hypothesis: str, line: int
) -> None:
    starts = line_starts(reference, str)
    assert starts is not None
    (found,) = occurrences(reference, hypothesis)
    assert _line_of(starts, found) == line


def test_a_run_scored_by_an_earlier_version_is_still_indexed(
    demo: tuple[Path, RunSpec], monkeypatch: pytest.MonkeyPatch
) -> None:
    """L'identité d'une observation couvre le code qui note : la comparer telle
    quelle refusait tout run d'avant une mise à jour (vu sur un banc réel)."""
    root, spec = demo
    monkeypatch.setattr(protocol, "protocol_sources", lambda: {"autre.py": "version"})
    assert _build(root, spec)


def test_a_view_changed_since_the_run_is_refused(demo: tuple[Path, RunSpec]) -> None:
    root, spec = demo
    view = spec.evaluation.views[0]
    views = (view.model_copy(update={"char_exclude": "§"}), *spec.evaluation.views[1:])
    evaluation = spec.evaluation.model_copy(update={"views": views})
    with pytest.raises(ErrorIndexError, match="protocole de la spec"):
        _build(root, spec.model_copy(update={"evaluation": evaluation}))


def test_the_index_reads_the_repetition_the_run_publishes(tmp_path: Path) -> None:
    """``--repeat`` publie la **dernière** répétition : l'index re-note celle-là, pas
    la première (D-426) — chaque répétition a ses clés dans le cache."""
    from cinoc.app.run_case import execute_run

    spec = demo_run_spec(write_demo_corpus(tmp_path))
    results, _ = execute_run(
        spec,
        registry=_registry(),
        code_version="t",
        paths_root=tmp_path,
        resume_store=ResumeStore(tmp_path / "cache"),
        repeat=2,
    )
    dump_run_result(results[-1], tmp_path / "demo.json")
    seen: list[int] = []
    real = error_index.run

    def spy(*args: object, **kwargs: object) -> object:
        seen.append(kwargs.get("repetition_id", 0))  # type: ignore[arg-type]
        return real(*args, **kwargs)  # type: ignore[arg-type]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(error_index, "run", spy)
        _build(tmp_path, spec)
    assert seen == [1]


def test_a_run_mixing_repetitions_is_not_indexed(demo: tuple[Path, RunSpec]) -> None:
    root, spec = demo
    path = root / "demo.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["usage"][0]["steps"][0]["produced_in"][1] = 3
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ErrorIndexError, match="mêle les répétitions"):
        _build(root, spec)


def test_a_grapheme_view_with_composed_graphemes_is_refused_with_its_remedy(
    tmp_path: Path,
) -> None:
    """D-455 : l'index compte en points de code. Une vue au graphème (le défaut)
    dont un texte a un graphème composé (q + tilde combinant) n'est pas indexée,
    et le refus dit pourquoi et le remède, au lieu d'un écart de comptes."""
    spec = demo_run_spec(write_demo_corpus(tmp_path))
    truths = sorted(
        p for p in tmp_path.rglob("*") if p.is_file() and p.suffix == ".txt"
    )
    assert truths
    for path in truths:
        path.write_text(path.read_text(encoding="utf-8") + " q̃", encoding="utf-8")
    assert any(v.character_unit == "grapheme" for v in spec.evaluation.views)
    result = run(
        spec,
        registry=_registry(),
        code_version="t",
        paths_root=tmp_path,
        resume_store=ResumeStore(tmp_path / "cache"),
    )
    dump_run_result(result, tmp_path / "demo.json")
    with pytest.raises(ErrorIndexError, match="character_unit: codepoint"):
        _build(tmp_path, spec)
    assert not index_path_for(tmp_path / "demo.json").exists()
