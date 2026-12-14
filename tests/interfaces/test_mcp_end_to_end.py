"""I11 (D-434) : le bout en bout de l'instrument agentique. Un agent, par une vraie
session client MCP en mémoire, sur une fixture à vérité terrain de mise en page :
il apprend ce que l'installation sait faire, lit le run, son incertitude, groupe et
cherche la structure, regarde la page à calques, écrit un constat cité ; puis le
même run part vers un suivi d'expériences (la correspondance, sans MLflow).

Chaque nombre lu en chemin retombe sur le même nombre publié : celui de la vue
d'ensemble, de l'index et de l'export est un seul nombre (H1, H3)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("mcp")

from cinoc.app.notebook import list_notes  # noqa: E402
from cinoc.app.results import load_run_result  # noqa: E402
from cinoc.app.tracking import tracking_runs  # noqa: E402
from cinoc.domain.run_spec import RunSpec  # noqa: E402
from tests.app.test_structure_index import _build, shaped  # noqa: E402,F401
from tests.interfaces.test_mcp_server import _json, _session  # noqa: E402


def test_an_agent_studies_a_layout_run_end_to_end(
    shaped: tuple[Path, RunSpec],  # noqa: F811
) -> None:
    from mcp.types import ImageContent, TextContent

    root, spec = shaped
    _build(root, spec)
    evidence = {"document": "p0", "view": "structure", "pipeline": "qc_g0", "line": 4}
    (
        _,
        engines,
        overview,
        inference,
        grouped,
        spurious,
        page,
        written,
        reserved,
    ) = _session(
        root,
        [
            ("engines_list", {}),
            ("run_overview", {"run": "run"}),
            ("inference", {"run": "run"}),
            ("structure_group", {"run": "run", "by": "types", "side": "output"}),
            (
                "structure_search",
                {"run": "run", "kind": "lines", "events": ["spurious"]},
            ),
            (
                "page_image",
                {
                    "run": "run",
                    "document": "p0",
                    "layers": ["truth", "qc_g0"],
                    "reading": "order",
                },
            ),
            (
                "note_add",
                {
                    "run": "run",
                    "document": "p0",
                    "view": "structure",
                    "pipeline": "qc_g0",
                    "line": 4,
                    "status": "a_resegmenter",
                    "text": "Une ligne parasite dans le bloc B : à resegmenter.",
                    "evidence": [evidence],
                },
            ),
            (
                "note_add",
                {
                    "run": "run",
                    "document": "p0",
                    "status": "confirme",
                    "text": "Confirmé.",
                    "evidence": [{"document": "p0"}],
                },
            ),
        ],
    )

    # 1. Ce que l'installation sait faire, par groupe de briques.
    assert {g["group"] for g in _json(engines)} >= {"engines", "segmenters"}

    # 2. Le run : une chaîne, une vue de structure, chaque agrégat avec ses effectifs.
    overview = _json(overview)
    assert overview["pipelines"] == ["qc_g0"] and "structure" in overview["views"]
    detection = next(
        a for a in overview["aggregates"] if a["metric"] == "region_detection"
    )
    assert (detection["support"], detection["expected"]) == (2, 2)

    # 3. L'incertitude : une seule chaîne, rien d'apparié à publier — la vue est
    #    nommée sans inférence, ce qui n'est pas « aucune différence ».
    inference = _json(inference)
    assert inference["paired"] == [] and inference["views_without"] == ["structure"]

    # 4. La structure groupée retombe sur la détection publiée (H1) : autant de
    #    zones de sortie que de vrais et faux positifs de la statistique publiée.
    grouped = _json(grouped)
    assert grouped["basis"] == ["region_detection"]
    result = load_run_result(root / "run.json")
    published = [
        s.stat
        for d in result.documents
        for s in d.scores
        if s.metric == "region_detection"
    ]
    assert sum(g["count"] for g in grouped["rows"]) == sum(
        s.tp + s.fp for s in published  # type: ignore[union-attr]
    )
    assert [(r["document"], r["line"]) for r in _json(spurious)["rows"]] == [("p0", 4)]

    # 5. La page à calques, et sa légende sans boîtes brutes.
    assert [type(c) for c in page.content] == [ImageContent, TextContent]
    legend = json.loads(page.content[1].text)
    assert legend["reading"] == "order" and legend["truth_seen_by"] == "qc_g0"

    # 6. Le constat, cité, au carnet ; le statut d'une personne est refusé.
    note = written.structuredContent
    assert note["author_kind"] == "agent" and note["status"] == "a_resegmenter"
    (kept,) = list_notes(root / "run.json", "p0")
    assert kept.evidence[0].model_dump(exclude_none=True) == evidence
    assert reserved.isError and "a_resegmenter" in reserved.content[0].text

    # 7. Le même run vers un suivi d'expériences : le nombre exporté est celui que
    #    l'agent a lu, avec les mêmes effectifs (H3).
    parent, child = tracking_runs(result)
    assert parent.params["n_documents"] == "2" and child.parent == parent.run_name
    assert child.metrics["structure/region_detection"] == detection["value"]
    assert child.metrics["structure/region_detection.support"] == 2
    assert child.metrics["structure/region_detection.expected"] == 2


def test_an_agent_reads_the_reference_corpus_as_the_bench_publishes_it(
    tmp_path: Path,
) -> None:
    """Le corpus de référence (BNL, trente pages, VT texte ; deux de ses
    moteurs) : l'index se construit — il refuse de contredire le banc (H1) —,
    les éditions groupées par l'agent retombent sur les comptes publiés du CER,
    et l'inférence publiée rend ses analyses de rangs sans en tirer de
    classement confirmatoire."""
    from cinoc.app import run
    from cinoc.app.error_index import build_error_index
    from cinoc.app.results import dump_run_result
    from cinoc.app.resume import ResumeStore
    from cinoc.evaluation.statistics import EditCounts
    from tests.app.test_error_index import _registry
    from tests.interfaces.test_real_corpus_bnl import bnl_run_spec

    full = bnl_run_spec(tmp_path)
    # Deux moteurs, la vue brute : trente pages, sans payer cinq index de plus.
    kept = ("fra", "deu")
    spec = full.model_copy(
        update={
            "pipelines": tuple(p for p in full.pipelines if p.name in kept),
            "adapter_kwargs": {f"precomputed:{k}": {"source_label": k} for k in kept},
            "evaluation": full.evaluation.model_copy(
                update={"views": full.evaluation.views[:1]}
            ),
        }
    )
    result = run(
        spec,
        registry=_registry(),
        code_version="t",
        paths_root=tmp_path,
        resume_store=ResumeStore(tmp_path / "cache"),
    )
    dump_run_result(result, tmp_path / "bnl.json")
    build_error_index(
        tmp_path / "bnl.json",
        spec,
        resume_dir=tmp_path / "cache",
        registry=_registry(),
        code_version="t",
        paths_root=tmp_path,
    )
    _, inference, kinds = _session(
        tmp_path,
        [
            ("inference", {"run": "bnl", "view": "text", "metric": "cer"}),
            (
                "errors_group",
                {"run": "bnl", "by": "kind", "view": "text", "pipelines": ["fra"]},
            ),
        ],
    )
    inference = _json(inference)
    assert inference["paired"] == []  # aucune famille déclarée : rien de confirmé
    assert inference["ranks"] and all(r["view"] == "text" for r in inference["ranks"])
    published = [
        s.stat
        for d in result.documents
        if d.view == "text" and d.pipeline == "fra"
        for s in d.scores
        if s.metric == "cer" and isinstance(s.stat, EditCounts)
    ]
    assert len(published) == 30
    assert sum(g["edits"] for g in _json(kinds)["rows"]) == sum(
        s.substitutions + s.deletions + s.insertions for s in published
    )
