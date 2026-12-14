"""I8 (D-431) : un agent lance des variantes d'une spec, dans la liste qu'une
personne a posée à côté d'elle (H2) — un réglage hors liste est refusé en le
nommant et journalisé, le budget reste celui de la personne, commun à tous."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

pytest.importorskip("mcp")

from cinoc.app.action_journal import JOURNAL_NAME, read_journal  # noqa: E402
from cinoc.interfaces._mcp_actions import AgentActions  # noqa: E402
from tests.interfaces.test_mcp_actions import (  # noqa: E402
    _error,
    _json,
    _session,
    _wait,
    dirs,  # noqa: F401
)

SOURCE = "tesseract.ocr.source_label"


def _declare(specs: Path, name: str, declared: dict[str, object]) -> None:
    (specs / name).write_text(yaml.safe_dump(declared), encoding="utf-8")


def test_an_agent_launches_a_declared_variant(dirs: tuple[Path, Path]) -> None:  # noqa: F811
    reports, specs = dirs
    _declare(specs, "config.variants.yaml", {SOURCE: ["tesseract"]})
    actions = AgentActions.build(reports, specs, 0)
    _, plan, launched, outside, unknown, as_spec = _session(
        actions,
        reports,
        [
            ("run_plan", {"spec": "config.yaml", "settings": {SOURCE: "tesseract"}}),
            ("run_launch", {"spec": "config.yaml", "settings": {SOURCE: "tesseract"}}),
            ("run_launch", {"spec": "config.yaml", "settings": {SOURCE: "kraken"}}),
            ("run_plan", {"spec": "config.yaml", "settings": {"pero.ocr.x": 1}}),
            ("run_plan", {"spec": "config.variants.yaml"}),
        ],
    )
    plan = _json(plan)
    assert plan["variants"] == [
        {"key": SOURCE, "type": "str", "label": plan["variants"][0]["label"],
         "values": ["tesseract"]},
    ]  # fmt: skip
    assert plan["settings"] == {SOURCE: "tesseract"} and plan["within_budget"]
    job_id = _json(launched)["job_id"]
    _wait(actions, job_id)
    _, status = _session(actions, reports, [("run_status", {"job_id": job_id})])
    status = _json(status)
    assert status["state"] == "done", status
    # Le nom du run porte le condensé des réglages, puis l'identifiant du lancement.
    assert status["report_name"].startswith("exemple-v")
    assert "hors des valeurs déclarées ('tesseract')" in _error(outside)
    assert "hors de la liste des variantes" in _error(unknown)
    assert "spec inconnue" in _error(as_spec)  # une liste n'est pas une spec

    journal = read_journal(reports / JOURNAL_NAME)
    accepted = next(r for r in journal if r.outcome == "accepted")
    assert f"{SOURCE}=tesseract" in accepted.detail  # target : le job
    refused = next(r for r in journal if r.outcome == "refused")
    assert f"{SOURCE}=kraken" in refused.target
    assert "hors des valeurs" in refused.detail


def test_a_spec_without_a_list_does_not_vary(dirs: tuple[Path, Path]) -> None:  # noqa: F811
    reports, specs = dirs
    actions = AgentActions.build(reports, specs, 0)
    _, plan, refused = _session(
        actions,
        reports,
        [
            ("run_plan", {"spec": "config.yaml"}),
            ("run_plan", {"spec": "config.yaml", "settings": {SOURCE: "tesseract"}}),
        ],
    )
    assert _json(plan)["variants"] == []
    assert "aucune liste de variantes" in _error(refused)


def test_a_variant_never_raises_the_budget(dirs: tuple[Path, Path]) -> None:  # noqa: F811
    reports, specs = dirs
    _declare(specs, "facturee.variants.yaml", {"p.v.temperature": {"min": 0, "max": 1}})
    actions = AgentActions.build(reports, specs, 0)
    _, plan, launched = _session(
        actions,
        reports,
        [
            ("run_plan", {"spec": "facturee.yaml",
                          "settings": {"p.v.temperature": 0.7}}),
            ("run_launch", {"spec": "facturee.yaml",
                            "settings": {"p.v.temperature": 0.7}}),
        ],
    )  # fmt: skip
    plan = _json(plan)
    assert plan["estimate"]["billed_calls"] == 1 and not plan["within_budget"]
    assert plan["budget"] == 0
    assert "budget de 0" in _error(launched)
