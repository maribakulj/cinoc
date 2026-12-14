"""Serveur MCP : un agent lit un run par le protocole, en lecture seule (D-405).

Les appels passent par une vraie session client ↔ serveur (en mémoire) : ce que
reçoit l'agent est ce que sérialise le SDK, pas ce que rend la fonction Python.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("mcp")
PIL = pytest.importorskip("PIL.Image")

from mcp.shared.memory import create_connected_server_and_client_session  # noqa: E402
from mcp.types import ImageContent, TextContent  # noqa: E402

from cinoc.app import run  # noqa: E402
from cinoc.app.demo import demo_run_spec, write_demo_corpus  # noqa: E402
from cinoc.app.error_index import build_error_index  # noqa: E402
from cinoc.app.modules import ModuleRegistry, register_default_modules  # noqa: E402
from cinoc.app.results import dump_run_result  # noqa: E402
from cinoc.app.resume import ResumeStore  # noqa: E402
from cinoc.app.run_query import ObservationQuery, query_observations  # noqa: E402
from cinoc.evaluation.result import RunResult  # noqa: E402
from cinoc.interfaces.mcp_server import (  # noqa: E402
    PAGE_PX,
    READ_TOOLS,
    build_server,
)


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, RunResult]:
    """Un dossier avec un run de démonstration, écrit à côté de ses images
    (les références d'image d'un ``RunResult`` sont relatives à ce dossier)."""
    root = tmp_path_factory.mktemp("runs")
    registry = ModuleRegistry()
    register_default_modules(registry)
    spec = demo_run_spec(write_demo_corpus(root))
    result = run(
        spec,
        registry=registry,
        code_version="t",
        paths_root=root,
        resume_store=ResumeStore(root / "cache"),
    )
    dump_run_result(result, root / "demo.json")
    build_error_index(
        root / "demo.json",
        spec,
        resume_dir=root / "cache",
        registry=registry,
        code_version="t",
        paths_root=root,
    )
    for document in result.documents:  # le corpus de démo ne porte pas d'images
        if document.image_ref and not (root / document.image_ref).exists():
            PIL.new("RGB", (1600, 1200), "white").save(root / document.image_ref)
    return root, result


def _session(root: Path, calls: list[tuple[str, dict[str, Any]]]) -> list[Any]:
    async def go() -> list[Any]:
        server = build_server(root)
        async with create_connected_server_and_client_session(
            server._mcp_server  # noqa: SLF001 — l'API du SDK pour un client en mémoire
        ) as client:
            listed = await client.list_tools()
            replies: list[Any] = [sorted(t.name for t in listed.tools)]
            for name, args in calls:
                replies.append(await client.call_tool(name, args))
            return replies

    return asyncio.run(go())


def _json(reply: Any) -> Any:
    assert not reply.isError, reply.content
    if reply.structuredContent is not None:
        content = reply.structuredContent
        return content.get("result", content)
    text = reply.content[0]
    assert isinstance(text, TextContent)
    return json.loads(text.text)


def test_the_server_offers_the_declared_tools(runs: tuple[Path, RunResult]) -> None:
    root, _ = runs
    (names,) = _session(root, [])
    # Sans dossier de specs, aucun outil d'action (D-412).
    assert names == sorted(READ_TOOLS)


def test_an_agent_reads_what_the_cli_reads(runs: tuple[Path, RunResult]) -> None:
    root, result = runs
    _, listed, page, overview = _session(
        root,
        [
            ("runs_list", {}),
            (
                "query",
                {"run": "demo", "view": "texte", "metric": "cer", "order": "desc"},
            ),
            ("run_overview", {"run": "demo"}),
        ],
    )
    assert _json(listed) == ["demo"]
    expected = query_observations(
        result, ObservationQuery(view="texte", metric="cer", order="desc")
    )
    assert _json(page) == expected.model_dump(mode="json")
    assert _json(overview)["run_id"] == result.manifest.run_id


def test_an_agent_sees_the_page_and_its_detail(runs: tuple[Path, RunResult]) -> None:
    root, result = runs
    document = result.documents[0].document_id
    _, detail, image = _session(
        root,
        [
            ("document_detail", {"run": "demo", "document": document}),
            ("page_image", {"run": "demo", "document": document}),
        ],
    )
    assert _json(detail)["document"] == document
    assert not image.isError
    (block,) = image.content
    assert isinstance(block, ImageContent)
    assert block.mimeType == "image/jpeg"
    with PIL.open(io.BytesIO(base64.b64decode(block.data))) as page:
        assert max(page.size) == PAGE_PX  # réduite, jamais l'original


def test_a_question_that_names_nothing_is_an_error_for_the_agent(
    runs: tuple[Path, RunResult],
) -> None:
    root, _ = runs
    _, unknown_run, outside, bad_metric = _session(
        root,
        [
            ("run_overview", {"run": "absent"}),
            ("run_overview", {"run": "../demo"}),
            ("query", {"run": "demo", "metric": "cerr"}),
        ],
    )
    for reply in (unknown_run, outside):
        assert reply.isError
        assert "introuvable" in reply.content[0].text
    assert bad_metric.isError and "cerr" in bad_metric.content[0].text


def test_compare_gives_the_deltas_of_cinoc_compare(
    runs: tuple[Path, RunResult],
) -> None:
    root, _ = runs
    _, reply = _session(root, [("compare", {"run_a": "demo", "run_b": "demo"})])
    compared = _json(reply)
    assert compared["run_a"] == compared["run_b"] == "demo"
    deltas = compared["deltas"]
    assert deltas and all(d["delta"] in (0.0, None) for d in deltas)
    assert all(d["support_a"] == d["support_b"] is not None for d in deltas)


def _numbers_without_provenance(node: Any, path: str = "") -> list[str]:
    """Les objets qui portent une valeur sans dire de quoi elle est la valeur."""
    if isinstance(node, list):
        return [
            miss
            for i, child in enumerate(node)
            for miss in _numbers_without_provenance(child, f"{path}[{i}]")
        ]
    if not isinstance(node, dict):
        return []
    misses = []
    # Un Δ apparié a pour pipeline sa paire (I2) : c'est sa provenance.
    who = {"pipeline", "pair", "pipelines"} & set(node)
    if {"value", "delta"} & set(node) and not ({"metric", "view"} <= set(node) and who):
        misses.append(path or "<racine>")
    for key, child in node.items():
        misses += _numbers_without_provenance(child, f"{path}.{key}")
    return misses


def test_every_number_comes_with_its_provenance(runs: tuple[Path, RunResult]) -> None:
    """G1 : aucun outil ne rend une valeur sans son run, sa vue, sa métrique et
    son pipeline ; les agrégats et les écarts portent leurs effectifs."""
    root, result = runs
    document = result.documents[0].document_id
    replies = _session(
        root,
        [
            ("run_overview", {"run": "demo"}),
            ("query", {"run": "demo", "metric": "cer", "order": "asc"}),
            ("document_detail", {"run": "demo", "document": document}),
            ("compare", {"run_a": "demo", "run_b": "demo"}),
            ("errors_search", {"run": "demo", "order": "edits"}),
            ("errors_group", {"run": "demo", "view": "texte"}),
        ],
    )[1:]
    overview, page, detail, compared, errors, groups = (_json(r) for r in replies)
    for answer in (errors, groups):
        assert answer["run_id"] == result.manifest.run_id
    assert errors["rows"] and all(
        {"view", "metric", "pipeline", "document"} <= set(row) for row in errors["rows"]
    )
    assert (groups["view"], groups["metrics"], groups["by"]) == (
        "texte",
        ["cer"],
        "confusion",
    )
    for answer in (overview, page, detail):
        assert answer["run_id"] == result.manifest.run_id
    assert {compared["run_a"], compared["run_b"]} == {result.manifest.run_id}
    for answer in (overview, page, detail, compared):
        assert _numbers_without_provenance(answer) == []
    assert all(row["support"] is not None for row in overview["aggregates"])


def test_an_agent_finds_errors_where_the_index_puts_them(
    runs: tuple[Path, RunResult],
) -> None:
    root, _ = runs
    _, grouped, found, missing = _session(
        root,
        [
            ("errors_group", {"run": "demo", "view": "texte", "by": "confusion"}),
            ("errors_search", {"run": "demo", "view": "texte", "contains": "ſ"}),
            ("errors_search", {"run": "demo", "view": "textes"}),
        ],
    )
    top = _json(grouped)["rows"][0]
    assert set(top["key"]) == {"reference", "hypothesis"} and top["occurrences"] >= 1
    rows = _json(found)["rows"]
    assert rows and all("ſ" in r["reference"] + r["hypothesis"] for r in rows)
    assert missing.isError and "textes" in missing.content[0].text


def test_an_agent_learns_what_this_install_can_do(
    runs: tuple[Path, RunResult],
) -> None:
    """I1 (D-424) : moteurs avec la raison d'une indisponibilité, recettes,
    profils et leur effet — ce que `cinoc list` imprime, en JSON."""
    root, _ = runs
    _, engines, recipes, profiles, preview = _session(
        root,
        [
            ("engines_list", {}),
            ("recipes_list", {"lang": "en"}),
            ("profiles_list", {}),
            ("profile_preview", {"text": "Il eſtoit", "profile": "heritage"}),
        ],
    )
    groups = _json(engines)
    assert [g["group"] for g in groups][:3] == ["engines", "segmenters", "processing"]
    bricks = [b for g in groups for b in g["bricks"]]
    assert any(b["kind"] == "precomputed" and b["available"] for b in bricks)
    assert all(b["available"] or b["detail"] for b in bricks)
    names = [r["name"] for r in _json(recipes)]
    assert "ocr_simple" in names
    assert "heritage" in _json(profiles)
    shown = _json(preview)
    assert shown["before"] == "Il eſtoit" and shown["after"] != shown["before"]


def test_an_unknown_profile_is_an_error_for_the_agent(
    runs: tuple[Path, RunResult],
) -> None:
    root, _ = runs
    _, reply = _session(root, [("profile_preview", {"text": "a", "profile": "zz"})])
    assert reply.isError and "zz" in reply.content[0].text


REFERENCE = (
    Path(__file__).resolve().parents[2]
    / "campaigns/2026-11-26-reference/v8/bnl-sans-cle.run_result.json"
)


def test_an_agent_reads_the_uncertainty_the_run_publishes(tmp_path: Path) -> None:
    """I2 (D-425) : l'inférence publiée, chaque ligne avec sa vue, sa métrique,
    sa paire et son statut ; deux runs distincts disent ce qui les distingue."""
    (tmp_path / "ref.json").write_bytes(REFERENCE.read_bytes())
    result = RunResult.model_validate_json(REFERENCE.read_bytes())
    other = result.model_copy(
        update={
            "manifest": result.manifest.model_copy(
                update={"run_id": "autre", "corpus_identity": None}
            )
        }
    )
    (tmp_path / "autre.json").write_text(other.model_dump_json(), encoding="utf-8")
    _, published, missing, compared = _session(
        tmp_path,
        [
            ("inference", {"run": "ref", "view": "texte", "metric": "cer"}),
            ("inference", {"run": "ref", "metric": "cerr"}),
            ("compare", {"run_a": "ref", "run_b": "autre"}),
        ],
    )
    report = _json(published)
    (line,) = report["paired"]
    assert line["status"] == "confirmatory" and line["view"] == "texte"
    assert report["ranks"] and report["families"]
    assert _numbers_without_provenance(report) == []
    assert missing.isError and "cerr" in missing.content[0].text
    issues = _json(compared)["comparability"]
    assert [i["kind"] for i in issues] == ["corpus_unknown"]
