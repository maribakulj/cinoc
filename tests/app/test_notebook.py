"""Le carnet de revue (D-410) : en ajout seul, une personne tranche, un agent
propose et cite ses preuves (G7), aucun chiffre ne change (G5)."""

from __future__ import annotations

import ast
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from cinoc.app import run
from cinoc.app.demo import demo_run_spec, write_demo_corpus
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.notebook import (
    Evidence,
    NotebookError,
    NoteInput,
    add_note,
    list_notes,
    notebook_path_for,
)
from cinoc.app.results import dump_run_result, load_run_result

CINOC = Path(__file__).resolve().parents[2] / "cinoc"


@pytest.fixture
def demo(tmp_path: Path) -> Path:
    registry = ModuleRegistry()
    register_default_modules(registry)
    spec = demo_run_spec(write_demo_corpus(tmp_path))
    dump_run_result(
        run(spec, registry=registry, code_version="t", paths_root=tmp_path),
        tmp_path / "demo.json",
    )
    return tmp_path / "demo.json"


def test_notes_are_appended_and_read_back_in_order(demo: Path) -> None:
    before = demo.read_bytes()
    first = add_note(
        demo,
        NoteInput(author="relecteur", document="folio_002", status="a_voir"),
        author_kind="person",
    )
    second = add_note(
        demo,
        NoteInput(
            author="relecteur",
            document="folio_002",
            view="texte",
            pipeline="pero",
            line=1,
            status="vt_fausse",
            text="la VT porte « ss » là où la page a « ſſ »",
        ),
        author_kind="person",
    )
    assert [n.id for n in list_notes(demo)] == [first.id, second.id]
    assert [n.status for n in list_notes(demo, "folio_002")] == ["a_voir", "vt_fausse"]
    assert list_notes(demo, "folio_001") == ()
    assert demo.read_bytes() == before  # G5 : le run n'a pas bougé
    assert notebook_path_for(demo).name == "demo.carnet.sqlite"


@pytest.mark.parametrize("status", ["confirme", "vt_fausse"])
def test_an_agent_proposes_a_person_decides(demo: Path, status: str) -> None:
    proof = (Evidence(document="folio_002", view="texte", pipeline="pero", line=1),)
    with pytest.raises(NotebookError, match="réservé aux personnes"):
        add_note(
            demo,
            NoteInput(
                author="agent", document="folio_002", status=status, evidence=proof
            ),
            author_kind="agent",
        )
    assert list_notes(demo) == ()


def test_an_agent_finding_cites_its_evidence_and_a_person_judges_it(
    demo: Path,
) -> None:
    with pytest.raises(NotebookError, match="preuves"):
        add_note(
            demo,
            NoteInput(author="agent", document="folio_002", text="ſ lu s"),
            author_kind="agent",
        )
    finding = add_note(
        demo,
        NoteInput(
            author="agent",
            document="folio_002",
            status="vt_suspecte",
            text="la VT normalise le s long",
            evidence=(Evidence(document="folio_002", view="texte", rank=0),),
        ),
        author_kind="agent",
    )
    assert finding.evidence[0].document == "folio_002"
    with pytest.raises(NotebookError, match="ne juge pas"):
        add_note(
            demo,
            NoteInput(
                author="agent",
                document="folio_002",
                answers=finding.id,
                verdict="juste",
                evidence=finding.evidence,
            ),
            author_kind="agent",
        )
    verdict = add_note(
        demo,
        NoteInput(
            author="relecteur",
            document="folio_002",
            answers=finding.id,
            verdict="juste",
        ),
        author_kind="person",
    )
    assert verdict.answers == finding.id
    with pytest.raises(NotebookError, match="pas un constat"):
        add_note(
            demo,
            NoteInput(
                author="relecteur",
                document="folio_002",
                answers=verdict.id,
                verdict="faux",
            ),
            author_kind="person",
        )


@pytest.mark.parametrize(
    ("fields", "named"),
    [
        ({"document": "folio_999"}, "folio_999"),
        ({"document": "folio_002", "view": "textes"}, "textes"),
        ({"document": "folio_002", "pipeline": "abby"}, "abby"),
    ],
)
def test_a_name_outside_the_run_is_refused_by_name(
    demo: Path, fields: dict[str, str], named: str
) -> None:
    with pytest.raises(NotebookError, match=named):
        add_note(
            demo,
            NoteInput(author="relecteur", status="a_voir", **fields),  # type: ignore[arg-type]
            author_kind="person",
        )


def test_an_empty_note_is_refused(demo: Path) -> None:
    with pytest.raises(NotebookError, match="dit quelque chose"):
        add_note(
            demo,
            NoteInput(author="relecteur", document="folio_002"),
            author_kind="person",
        )


def test_no_measurement_reads_the_notebook() -> None:
    """G5 : ni la mesure, ni le pipeline, ni le rapport, ni l'orchestrateur
    n'importent le carnet."""
    forbidden = ("cinoc.app.notebook", "cinoc.adapters.storage.notebook_store")
    readers = []
    for path in CINOC.rglob("*.py"):
        package = path.relative_to(CINOC).parts[0]
        if package not in (
            "domain",
            "formats",
            "evaluation",
            "pipeline",
            "reports",
        ) and (path.name not in ("orchestrator.py", "error_index.py", "archive.py")):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module in forbidden:
                readers.append(str(path.relative_to(CINOC)))
    assert readers == []


def test_a_note_says_when_the_run_was_replaced(demo: Path) -> None:
    """D-418 : le carnet est rangé sous le nom du run ; si le fichier en devient un
    autre, ses notes ne passent pas pour des notes sur le nouveau."""
    finding = add_note(
        demo,
        NoteInput(
            author="agent",
            document="folio_002",
            text="ſ lu s",
            evidence=(Evidence(document="folio_002"),),
        ),
        author_kind="agent",
    )
    assert not finding.stale
    verdict = NoteInput(
        author="relecteur", document="folio_001", answers=finding.id, verdict="juste"
    )
    with pytest.raises(NotebookError, match="porte sur 'folio_002'"):
        add_note(demo, verdict, author_kind="person")
    result = load_run_result(demo)
    other = result.manifest.model_copy(update={"run_id": "autre"})
    dump_run_result(result.model_copy(update={"manifest": other}), demo)
    (old,) = list_notes(demo)
    assert old.stale and old.text == "ſ lu s"
    verdict = verdict.model_copy(update={"document": "folio_002"})
    with pytest.raises(NotebookError, match="autre résultat"):
        add_note(demo, verdict, author_kind="person")


def test_a_notebook_written_before_results_were_recorded_still_reads(
    demo: Path,
) -> None:
    """Un carnet d'avant D-418 ne sait pas sur quel résultat il porte : ses notes se
    relisent, et se disent d'un autre résultat plutôt que de celui-ci."""
    note = NoteInput(author="relecteur", document="folio_001", text="à revoir")
    add_note(demo, note, author_kind="person")
    with closing(sqlite3.connect(notebook_path_for(demo))) as connection:
        connection.execute("ALTER TABLE notes DROP COLUMN result")
        connection.commit()
    add_note(demo, note, author_kind="person")
    assert [n.stale for n in list_notes(demo)] == [True, False]
