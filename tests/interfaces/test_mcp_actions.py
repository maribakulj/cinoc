"""Un agent agit par MCP (D-412) : lancer, suivre, re-noter, annuler — dans
le budget qu'une personne a posé, chaque action au journal.

Les appels passent par une vraie session client ↔ serveur (en mémoire), comme
``test_mcp_server`` ; le run lancé est un vrai run, sur la spec d'exemple
(moteurs pré-calculés : aucun appel facturé).
"""

from __future__ import annotations

import asyncio
import json
import shutil
import time
from pathlib import Path
from typing import Any

import pytest
import yaml

pytest.importorskip("mcp")

from mcp.shared.memory import create_connected_server_and_client_session  # noqa: E402
from mcp.types import TextContent  # noqa: E402

from cinoc.app import run_case  # noqa: E402
from cinoc.app.action_journal import JOURNAL_NAME, read_journal  # noqa: E402
from cinoc.domain.errors import CinocError  # noqa: E402
from cinoc.interfaces._cli_parser import build_parser  # noqa: E402
from cinoc.interfaces._mcp_actions import ACTION_TOOLS, AgentActions  # noqa: E402
from cinoc.interfaces._mcp_command import run_mcp  # noqa: E402
from cinoc.interfaces.mcp_server import TOOLS, build_server  # noqa: E402
from cinoc.pipeline.run_control import RunControl  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

#: Une spec facturée : un modèle au jeton d'un fournisseur de la table de tarifs.
_FACTUREE = {
    "corpus": {"name": "c", "documents": [{"id": "d", "image_uri": "d.png"}]},
    "pipelines": [
        {
            "name": "p",
            "initial_inputs": ["image"],
            "steps": [
                {
                    "id": "v",
                    "kind": "vlm",
                    "adapter_name": "openai:g",
                    "input_types": ["image"],
                    "output_types": ["raw_text"],
                }
            ],
        }
    ],
    "evaluation": {
        "views": [
            {"name": "t", "candidate_types": ["raw_text"], "metric_names": ["cer"]}
        ]
    },
    "adapter_kwargs": {
        "openai:g": {"label": "g", "model": "gpt-4o-mini", "role": "zero_shot"}
    },
}


@pytest.fixture
def dirs(tmp_path: Path) -> tuple[Path, Path]:
    reports = tmp_path / "reports"
    specs = reports / "specs"
    shutil.copytree(EXAMPLES, specs)
    (specs / "d.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (specs / "facturee.yaml").write_text(yaml.safe_dump(_FACTUREE), encoding="utf-8")
    return reports, specs


def _session(
    actions: AgentActions | None, reports: Path, calls: list[Any]
) -> list[Any]:
    async def go() -> list[Any]:
        server = build_server(reports, actions)
        async with create_connected_server_and_client_session(
            server._mcp_server  # noqa: SLF001 — client en mémoire du SDK
        ) as client:
            listed = await client.list_tools()
            replies: list[Any] = [{t.name: t for t in listed.tools}]
            for call in calls:
                if callable(call):
                    call()
                    continue
                name, args = call
                replies.append(await client.call_tool(name, args))
            return replies

    return asyncio.run(go())


def _json(reply: Any) -> Any:
    assert not reply.isError, reply.content
    if reply.structuredContent is not None:
        return reply.structuredContent.get("result", reply.structuredContent)
    text = reply.content[0]
    assert isinstance(text, TextContent)
    return json.loads(text.text)


def _error(reply: Any) -> str:
    assert reply.isError
    text = reply.content[0]
    assert isinstance(text, TextContent)
    return text.text


def _wait(actions: AgentActions, job_id: str) -> None:
    assert actions.runner.join(job_id, 60)


def test_action_tools_exist_only_when_a_person_opens_them(
    dirs: tuple[Path, Path],
) -> None:
    reports, specs = dirs
    (lus,) = _session(None, reports, [])
    assert not set(lus) & set(ACTION_TOOLS)
    (tous,) = _session(AgentActions.build(reports, specs, 0), reports, [])
    assert sorted(tous) == sorted(TOOLS)
    # Le budget n'est l'argument d'aucun outil : l'agent ne peut pas le relever.
    for name in ACTION_TOOLS:
        assert "budget" not in tous[name].inputSchema.get("properties", {})


def test_an_agent_launches_a_free_run_and_rescores_it(dirs: tuple[Path, Path]) -> None:
    reports, specs = dirs
    actions = AgentActions.build(reports, specs, 0)
    _, plan, launched = _session(
        actions,
        reports,
        [
            ("run_plan", {"spec": "config.yaml"}),
            ("run_launch", {"spec": "config.yaml"}),
        ],
    )
    plan = _json(plan)
    assert plan["estimate"]["billed_calls"] == 0 and plan["within_budget"]
    job_id = _json(launched)["job_id"]
    _wait(actions, job_id)

    _, status, rescored = _session(
        actions,
        reports,
        [
            ("run_status", {"job_id": job_id}),
            ("run_rescore", {"spec": "config.yaml", "job_id": job_id}),
        ],
    )
    status = _json(status)
    assert status["state"] == "done", status
    assert (reports / f"{status['report_name']}.json").is_file()
    assert (reports / f"{_json(rescored)['run']}.json").is_file()
    # D-426 : le run de l'agent et sa re-notation ont leur index des erreurs.
    assert status["error_index"] == "built", status
    assert _json(rescored)["error_index"] == "built", _json(rescored)
    _, found = _session(
        actions,
        reports,
        [("errors_search", {"run": status["report_name"], "limit": 1})],
    )
    assert _json(found)["total"] >= 1

    journal = read_journal(reports / JOURNAL_NAME)
    assert [(r.actor, r.transport, r.action, r.outcome) for r in journal] == [
        ("agent", "mcp", "run_launch", "accepted"),
        ("agent", "mcp", "error_index", "done"),
        ("agent", "mcp", "run_end", "done"),
        ("agent", "mcp", "run_rescore", "done"),
        ("agent", "mcp", "error_index", "done"),
    ]


def test_a_billed_run_over_budget_is_refused_and_journaled(
    dirs: tuple[Path, Path],
) -> None:
    reports, specs = dirs
    actions = AgentActions.build(reports, specs, 0)
    _, plan, launched = _session(
        actions,
        reports,
        [
            ("run_plan", {"spec": "facturee.yaml"}),
            ("run_launch", {"spec": "facturee.yaml"}),
        ],
    )
    plan = _json(plan)
    assert plan["estimate"]["billed_calls"] == 1
    assert not plan["within_budget"] and "budget de 0" in plan["refusal"]
    assert "budget de 0" in _error(launched)
    (ligne,) = read_journal(reports / JOURNAL_NAME)
    assert (ligne.actor, ligne.action, ligne.outcome) == (
        "agent",
        "run_launch",
        "refused",
    )
    assert ligne.target == "facturee.yaml" and "budget de 0" in ligne.detail


def test_the_budget_is_shared_by_every_run_the_agent_launches(
    dirs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-415 : avec un budget d'un appel, un agent lançait autant de runs d'un
    appel qu'il voulait. Un run accepté engage ses appels, même s'il échoue."""

    def _echoue(*_a: object, **_k: object) -> None:
        raise CinocError("moteur remplacé")

    monkeypatch.setattr(run_case, "run_orchestrator", _echoue)
    reports, specs = dirs
    actions = AgentActions.build(reports, specs, 1)
    _, premier, second, plan, gratuit = _session(
        actions,
        reports,
        [
            ("run_launch", {"spec": "facturee.yaml"}),
            ("run_launch", {"spec": "facturee.yaml"}),
            ("run_plan", {"spec": "facturee.yaml"}),
            ("run_launch", {"spec": "config.yaml"}),
        ],
    )
    for accepte in (premier, gratuit):
        _wait(actions, _json(accepte)["job_id"])
    assert "dont 1 déjà engagé" in _error(second)
    plan = _json(plan)
    assert (plan["budget"], plan["engaged"], plan["within_budget"]) == (1, 1, False)
    lancements = [
        r.outcome
        for r in read_journal(reports / JOURNAL_NAME)
        if r.action == "run_launch"
    ]
    assert lancements == ["accepted", "refused", "accepted"]


def test_the_budget_holds_during_the_run_retries_included(
    dirs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-417 : un appel coupé après envoi a pu être facturé. Recommencé, il en
    consommait deux pour un de prévu ; le budget n'était vérifié qu'avant."""
    import httpx

    from cinoc.adapters._resilience import call_resilient
    from cinoc.domain.deadline import Deadline

    partis: list[int] = []

    def _moteur(*_a: object, control: RunControl, **_k: object) -> None:
        def coupe() -> None:
            partis.append(1)
            raise httpx.ReadTimeout("coupé")

        call_resilient(
            "openai",
            coupe,
            deadline=Deadline.in_seconds(60),
            control=control,
            billable=True,
            sleep=lambda _s: None,
        )

    monkeypatch.setattr(run_case, "run_orchestrator", _moteur)
    reports, specs = dirs
    actions = AgentActions.build(reports, specs, 3)
    _, launched = _session(
        actions, reports, [("run_launch", {"spec": "facturee.yaml"})]
    )
    _wait(actions, _json(launched)["job_id"])
    assert len(partis) == 3  # cinq tentatives possibles, trois permises
    assert actions.engaged == 3  # le budget, pas un prévu et trois perdus
    _, refuse = _session(actions, reports, [("run_launch", {"spec": "facturee.yaml"})])
    assert "déjà engagé" in _error(refuse)


def test_an_agent_never_replaces_a_result(dirs: tuple[Path, Path]) -> None:
    """D-417 : deux lancements de la même spec, puis une re-notation, remplaçaient
    le résultat qui portait le même nom de run — celui d'une personne compris."""
    reports, specs = dirs
    spec = yaml.safe_load((specs / "config.yaml").read_text(encoding="utf-8"))
    (reports / f"{spec['run_id']}.json").write_text("celui d'une personne", "utf-8")
    actions = AgentActions.build(reports, specs, 0)
    _, *launched = _session(
        actions, reports, [("run_launch", {"spec": "config.yaml"})] * 2
    )
    jobs = [_json(reply)["job_id"] for reply in launched]
    for job in jobs:
        _wait(actions, job)
    _, rescored = _session(
        actions,
        reports,
        [("run_rescore", {"spec": "config.yaml", "job_id": jobs[0]})],
    )
    names = {
        *(actions.runner.store.get(job).report_name for job in jobs),  # type: ignore[union-attr]
        _json(rescored)["run"],
    }
    assert len(names) == 3 and all((reports / f"{n}.json").is_file() for n in names)
    assert (reports / f"{spec['run_id']}.json").read_text("utf-8") == (
        "celui d'une personne"
    )


def test_the_images_of_a_launched_run_can_be_read(dirs: tuple[Path, Path]) -> None:
    """G9 : ``page_image`` rend la page d'un run lancé ici, dont le corpus est sous
    le dossier des specs ; ses références étaient relatives à ce dossier-là."""
    from PIL import Image

    reports, specs = dirs
    document = yaml.safe_load((specs / "config.yaml").read_text("utf-8"))["corpus"][
        "documents"
    ][0]
    Image.new("L", (80, 60), 255).save(specs / document["image_uri"])
    actions = AgentActions.build(reports, specs, 0)
    _, launched = _session(actions, reports, [("run_launch", {"spec": "config.yaml"})])
    job_id = _json(launched)["job_id"]
    _wait(actions, job_id)
    job = actions.runner.store.get(job_id)
    assert job is not None and job.report_name is not None, job
    _, page = _session(
        actions,
        reports,
        [("page_image", {"run": job.report_name, "document": document["id"]})],
    )
    assert not page.isError, page.content


def test_specs_outside_the_reports_folder_are_refused(
    dirs: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    reports, specs = dirs
    ailleurs = shutil.copytree(specs, tmp_path / "ailleurs")
    args = build_parser().parse_args(
        ["mcp", "--reports-dir", str(reports), "--specs-dir", str(ailleurs)]
    )
    assert run_mcp(args) == 1
    assert "ne pourraient pas y être relues" in capsys.readouterr().err


def test_an_agent_cannot_reach_outside_the_specs_or_archives(
    dirs: tuple[Path, Path],
) -> None:
    reports, specs = dirs
    actions = AgentActions.build(reports, specs, 0)
    _, hors, archive = _session(
        actions,
        reports,
        [
            ("run_launch", {"spec": "../specs/config.yaml"}),
            ("run_rescore", {"spec": "config.yaml", "job_id": "../.."}),
        ],
    )
    assert "spec inconnue" in _error(hors)
    assert "aucune archive" in _error(archive)
    assert [r.outcome for r in read_journal(reports / JOURNAL_NAME)] == [
        "refused",
        "refused",
    ]


def test_a_cancel_is_journaled(dirs: tuple[Path, Path]) -> None:
    reports, specs = dirs
    actions = AgentActions.build(reports, specs, 0)
    _, launched = _session(actions, reports, [("run_launch", {"spec": "config.yaml"})])
    job_id = _json(launched)["job_id"]
    _, cancelled = _session(actions, reports, [("run_cancel", {"job_id": job_id})])
    _wait(actions, job_id)
    actions_journal = [
        (r.action, r.outcome) for r in read_journal(reports / JOURNAL_NAME)
    ]
    assert actions_journal[0] == ("run_launch", "accepted")
    if _json(cancelled)["cancelled"]:
        assert ("run_cancel", "accepted") in actions_journal
    # Fini avant l'annulation, ou annulé : la fin du job a sa ligne.
    assert actions_journal[-1][0] == "run_end"


def test_no_action_tool_in_public_mode(
    dirs: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    reports, specs = dirs
    monkeypatch.setenv("CINOC_PUBLIC_MODE", "1")
    args = build_parser().parse_args(
        ["mcp", "--reports-dir", str(reports), "--specs-dir", str(specs)]
    )
    assert run_mcp(args) == 1
    assert "mode public" in capsys.readouterr().err


def test_the_web_journals_the_runs_it_launches(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from cinoc.interfaces.web.app import create_app
    from cinoc.interfaces.web.security.csrf import CSRF_HEADER

    data = tmp_path / "data"
    client = TestClient(
        create_app(reports_dir=tmp_path, data_dir=data, rate_limit=1000)
    )
    job_id = client.post("/api/runs", json={}, headers={CSRF_HEADER: "1"}).json()[
        "job_id"
    ]
    for _ in range(200):
        if client.get(f"/api/runs/{job_id}").json()["state"] in {"done", "failed"}:
            break
        time.sleep(0.05)
    journal = read_journal(data / JOURNAL_NAME)
    assert [(r.actor, r.transport, r.action) for r in journal][:1] == [
        ("person", "web", "run_launch")
    ]
    assert journal[-1].action == "run_end"
