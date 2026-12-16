"""La structure dans l'index des erreurs (I4, D-427) : zones et événements de
lignes de toutes les pages, rangés sans plafond, et qui retombent sur les
statistiques publiées (H1) — sinon l'index est refusé."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cinoc.app import run
from cinoc.app.error_index import ErrorIndexError, build_error_index
from cinoc.app.error_search import describe_index
from cinoc.app.qc_corpus import qc_corpus
from cinoc.app.qc_recipe import QC_RECIPES_DIR
from cinoc.app.recipe_queue import plan_recipe_run, recipe_entries
from cinoc.app.results import dump_run_result, load_run_result
from cinoc.app.resume import ResumeStore
from cinoc.app.structure_search import (
    StructureQuery,
    group_structure,
    search_structure,
)
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.statistics import MatchCounts, Proportion
from tests.app.test_region_error_index import _NS, _TRUTH, _alto, _registry


def _line(rid: str, x: int, y: int, width: int, text: str, height: int = 60) -> str:
    return (
        f'<TextLine ID="{rid}" HPOS="{x}" VPOS="{y}" WIDTH="{width}" '
        f'HEIGHT="{height}">'
        f'<String CONTENT="{text}"/></TextLine>'
    )


def _block(rid: str, x: int, y: int, width: int, height: int, lines: str) -> str:
    return (
        f'<TextBlock ID="{rid}" HPOS="{x}" VPOS="{y}" WIDTH="{width}" '
        f'HEIGHT="{height}">{lines}</TextBlock>'
    )


#: Une sortie qui fait tout : une ligne lue à travers les deux colonnes (fusion,
#: traversée), une ligne coupée en deux, une ligne manquée, une ligne parasite
#: (dans un bloc de la VT, entre deux de ses lignes : hors de tout bloc, elle
#: serait « hors référence », que les autres métriques ne jugent pas).
_OUTPUT = (
    f'<alto xmlns="{_NS}"><Layout><Page ID="P1" WIDTH="1000" HEIGHT="500">'
    "<PrintSpace>"
    + _block("A", 50, 95, 900, 70, _line("A1", 50, 100, 900, "LE MOT LE CIEL"))
    + _block(
        "B", 50, 195, 400, 70,
        _line("B1", 50, 200, 190, "EN") + _line("B2", 260, 200, 190, "GRANDE"),
    )  # fmt: skip
    + _block("C", 550, 162, 400, 34, _line("C1", 550, 165, 400, "BRUIT", 28))
    + "</PrintSpace></Page></Layout></alto>"
)


@pytest.fixture
def shaped(tmp_path: Path) -> tuple[Path, RunSpec]:
    """La chaîne G0 sur deux pages : ``p0`` mal segmentée, ``p1`` exacte."""
    from PIL import Image

    folder = tmp_path / "corpus"
    folder.mkdir()
    for name, output in (("p0", _OUTPUT), ("p1", _alto(_TRUTH, dy=8))):
        Image.new("L", (1000, 500), 255).save(folder / f"{name}.png")
        (folder / f"{name}.xml").write_text(output, encoding="utf-8")
        (folder / f"{name}.gt.xml").write_text(_alto(_TRUTH), encoding="utf-8")
    spec = plan_recipe_run(
        qc_corpus(folder).corpus,
        recipe_entries(("qc_g0",), directory=QC_RECIPES_DIR),
        run_id="qc",
        directory=QC_RECIPES_DIR,
    )
    result = run(
        spec,
        registry=_registry(),
        code_version="t",
        resume_store=ResumeStore(tmp_path / "cache"),
        paths_root=tmp_path,  # images relatives au dossier : la page les relit
    )
    dump_run_result(result, tmp_path / "run.json")
    return tmp_path, spec


def _build(root: Path, spec: RunSpec) -> str:
    return build_error_index(
        root / "run.json",
        spec,
        resume_dir=root / "cache",
        registry=_registry(),
        code_version="t",
        paths_root=root,
    ).fingerprint


def _stat(root: Path, document: str, metric: str) -> object:
    result = load_run_result(root / "run.json")
    return next(
        s.stat
        for d in result.documents
        if d.document_id == document
        for s in d.scores
        if s.metric == metric
    )


def test_the_zones_fall_back_on_the_published_detection(
    shaped: tuple[Path, RunSpec],
) -> None:
    root, spec = shaped
    first = _build(root, spec)
    assert _build(root, spec) == first  # G3, structure comprise
    path = root / "run.json"
    described = describe_index(path)
    assert described.structure_views == ("structure",)
    assert described.zones > 0 and described.line_events > 0
    for document in ("p0", "p1"):
        stat = _stat(root, document, "region_detection")
        assert isinstance(stat, MatchCounts)
        rows = search_structure(
            path, StructureQuery(documents=(document,), limit=500)
        ).rows
        truth = [r for r in rows if r["side"] == "truth"]
        output = [r for r in rows if r["side"] == "output"]
        paired = [r for r in output if r["pair"] is not None]
        assert (len(paired), len(output) - len(paired), len(truth) - len(paired)) == (
            stat.tp, stat.fp, stat.fn,
        )  # fmt: skip
    # Chaque zone a sa page, sa boîte en pixels de sa page, son rang de lecture.
    zone = search_structure(path, StructureQuery(documents=("p1",), limit=1)).rows[0]
    assert zone["page"] == 1 and zone["page_width"] == 1000
    assert zone["x0"] == 50 and zone["reading"] == 1


def test_the_line_events_fall_back_on_the_published_line_metrics(
    shaped: tuple[Path, RunSpec],
) -> None:
    root, spec = shaped
    _build(root, spec)
    path = root / "run.json"
    page = search_structure(
        path, StructureQuery(kind="lines", documents=("p0",), limit=500)
    )
    events = {(r["side"], r["event"], r["line"]) for r in page.rows}
    assert ("output", "spurious", 4) in events
    assert ("output", "crossing", 1) in events
    assert {("truth", "merged", 1), ("truth", "merged", 3)} <= events
    assert ("truth", "split", 2) in events
    assert ("truth", "missed", 4) in events
    for metric, event in (
        ("line_split_rate", "split"),
        ("line_merge_rate", "merged"),
        ("line_spurious_rate", "spurious"),
        ("line_cross_region_rate", "crossing"),
    ):
        stat = _stat(root, "p0", metric)
        assert isinstance(stat, Proportion)
        assert sum(r["event"] == event for r in page.rows) == stat.count, metric
    missed = _stat(root, "p0", "line_missed_char_rate")
    assert isinstance(missed, Proportion)
    assert sum(r["chars"] for r in page.rows if r["event"] == "missed") == (
        missed.count
    )
    assert search_structure(
        path, StructureQuery(kind="lines", documents=("p1",))
    ).rows == ()


def test_groups_name_their_side(shaped: tuple[Path, RunSpec]) -> None:
    root, spec = shaped
    _build(root, spec)
    path = root / "run.json"
    groups = group_structure(path, StructureQuery(kind="lines"), "event")
    assert {(g.key["side"], g.key["event"]) for g in groups.rows} >= {
        ("output", "spurious"),
        ("truth", "missed"),
    }
    by_status = group_structure(path, StructureQuery(side="output"), "status")
    assert all(g.key["side"] == "output" for g in by_status.rows)
    assert sum(g.count for g in by_status.rows) == len(
        search_structure(path, StructureQuery(side="output", limit=500)).rows
    )
    with pytest.raises(ErrorIndexError, match="regroupement"):
        group_structure(path, StructureQuery(), "event")
    with pytest.raises(ErrorIndexError, match="inconnu"):
        search_structure(path, StructureQuery(events=("nope",)))
    with pytest.raises(ErrorIndexError, match="aucune structure"):
        search_structure(path, StructureQuery(view="absente"))


@pytest.mark.parametrize(
    ("metric", "changes", "message"),
    [
        ("region_detection", {"tp": -1, "fn": 1}, "ne retombent pas sur"),
        ("line_split_rate", {"count": 1}, "line_split_rate en publie"),
    ],
)
def test_structure_that_would_contradict_the_run_is_refused(
    shaped: tuple[Path, RunSpec], metric: str, changes: dict[str, int], message: str
) -> None:
    """H1 : une statistique publiée que les zones ou les événements ne retrouvent
    pas — l'index est refusé, et n'est pas écrit."""
    root, spec = shaped
    path = root / "run.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for document in data["documents"]:
        for score in document["scores"]:
            if document["document_id"] == "p1" and score["metric"] == metric:
                for field, delta in changes.items():
                    score["stat"][field] += delta
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ErrorIndexError, match=message):
        _build(root, spec)
    assert not path.with_name("run.errors.sqlite").exists()


def test_the_command_line_reads_the_same_structure(
    shaped: tuple[Path, RunSpec], capsys: pytest.CaptureFixture[str]
) -> None:
    from cinoc.interfaces.cli import main

    root, spec = shaped
    _build(root, spec)
    path = str(root / "run.json")
    assert main(["errors", "structure", path, "--lines", "--event", "spurious"]) == 0
    out = capsys.readouterr().out
    assert "output ligne 4 : spurious" in out and "1 sur 1" in out
    assert main(["errors", "structure", path, "--group-by", "status", "--json"]) == 0
    groups = json.loads(capsys.readouterr().out)
    expected = group_structure(root / "run.json", StructureQuery(), "status")
    assert groups == expected.model_dump(mode="json")
