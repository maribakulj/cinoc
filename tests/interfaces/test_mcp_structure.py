"""I5 (D-428) : un agent cherche et groupe la structure d'un run par MCP — zones et
événements de lignes de l'index, avec leur provenance, ce que lit
``cinoc errors structure``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("mcp")

from cinoc.app.structure_search import (  # noqa: E402
    StructureQuery,
    group_structure,
    search_structure,
)
from cinoc.domain.run_spec import RunSpec  # noqa: E402
from cinoc.interfaces.mcp_server import READ_TOOLS  # noqa: E402
from tests.app.test_structure_index import _build, shaped  # noqa: E402,F401
from tests.interfaces.test_mcp_server import _json, _session  # noqa: E402


def test_an_agent_reads_the_structure_the_command_line_reads(
    shaped: tuple[Path, RunSpec],  # noqa: F811
) -> None:
    root, spec = shaped
    _build(root, spec)
    assert {"structure_search", "structure_group"} <= set(READ_TOOLS)
    _, zones, events, types, refused = _session(
        root,
        [
            ("structure_search", {"run": "run", "documents": ["p0"]}),
            (
                "structure_search",
                {"run": "run", "kind": "lines", "events": ["spurious"]},
            ),
            ("structure_group", {"run": "run", "by": "types", "side": "output"}),
            ("structure_group", {"run": "run", "kind": "lines", "by": "types"}),
        ],
    )
    zones, events, types = _json(zones), _json(events), _json(types)
    path = root / "run.json"
    expected = search_structure(path, StructureQuery(documents=("p0",)))
    assert zones == expected.model_dump(mode="json")
    # Provenance : chaque ligne dit sa vue, son pipeline, son document, sa page ;
    # la réponse dit sur quelles statistiques publiées elle retombe (H1).
    assert zones["basis"] == ["region_detection"]
    assert all(
        {"view", "pipeline", "document", "page", "side"} <= set(r)
        for r in zones["rows"]
    )
    assert [(r["document"], r["line"]) for r in events["rows"]] == [("p0", 4)]
    assert "line_spurious_rate" in events["basis"]
    grouped = group_structure(path, StructureQuery(side="output"), "types")
    assert types == grouped.model_dump(mode="json")
    assert all(set(g["key"]) == {"side", "truth_category", "output_category"}
               for g in types["rows"])  # fmt: skip
    assert refused.isError and "regroupement" in refused.content[0].text


def test_the_diagnosis_looks_at_the_layout_before_concluding() -> None:
    from cinoc.interfaces.mcp_server import _DIAGNOSE

    assert "structure_group" in _DIAGNOSE and "structure_search" in _DIAGNOSE
    step = _DIAGNOSE[_DIAGNOSE.index("structure_group") :]
    assert "page_image" in step.split("5.")[0]


def test_an_agent_looks_at_the_page_with_its_layers(
    shaped: tuple[Path, RunSpec],  # noqa: F811
) -> None:
    """I6 (D-429) : ``page_image`` dessine les couches demandées et rend leur
    légende ; sans ``layers``, la page nue comme avant."""
    from mcp.types import ImageContent, TextContent

    root, spec = shaped
    _build(root, spec)
    _, bare, layered, refused = _session(
        root,
        [
            ("page_image", {"run": "run", "document": "p0"}),
            (
                "page_image",
                {"run": "run", "document": "p0", "layers": ["truth", "qc_g0"]},
            ),
            ("page_image", {"run": "run", "document": "p0", "layers": ["nope"]}),
        ],
    )
    assert [type(c) for c in bare.content] == [ImageContent]
    assert not layered.isError
    kinds = [type(c) for c in layered.content]
    assert kinds == [ImageContent, TextContent]
    legend = json.loads(layered.content[1].text)
    assert legend["truth_seen_by"] == "qc_g0" and legend["legend"]
    assert "boxes" not in legend
    assert refused.isError and "couche" in refused.content[0].text
