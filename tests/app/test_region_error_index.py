"""L'index des erreurs d'un run qui ne note que la mise en page (D-416) : les
éditions du CER par région de la VT, à leur place — le cas d'une campagne de
contrôle de segmentation, dont l'index restait vide."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cinoc.adapters.storage.error_index_store import ErrorIndexStore
from cinoc.app import run
from cinoc.app._indexed_unit import REGION_SEPARATOR
from cinoc.app.document_errors import document_errors, line_box
from cinoc.app.error_index import (
    ErrorIndexError,
    build_error_index,
    index_path_for,
)
from cinoc.app.error_search import (
    OccurrenceQuery,
    describe_index,
    group_occurrences,
    search_occurrences,
)
from cinoc.app.indexed_metrics import indexed_metrics
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.qc_corpus import qc_corpus
from cinoc.app.qc_recipe import QC_RECIPES_DIR
from cinoc.app.recipe_queue import plan_recipe_run, recipe_entries
from cinoc.app.results import dump_run_result, load_run_result
from cinoc.app.resume import ResumeStore
from cinoc.domain.evaluation import TriageRule
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.statistics import ErrorCounts

_NS = "http://www.loc.gov/standards/alto/ns-v4#"

#: Deux colonnes de deux lignes : (colonne, ligne) → texte.
_TRUTH = (("LE MOT", "EN GRANDE"), ("LE CIEL", "EST BLEU"))


def _alto(columns: tuple[tuple[str, ...], ...], *, dy: int = 0) -> str:
    """Une page 1000 × 500, une colonne par bloc, décalée de ``dy`` pixels."""

    def block(rid: str, x: int, width: int, texts: tuple[str, ...]) -> str:
        lines = "".join(
            f'<TextLine ID="{rid}L{k}" HPOS="{x}" VPOS="{100 + 100 * k + dy}" '
            f'WIDTH="{width}" HEIGHT="60"><String CONTENT="{text}"/></TextLine>'
            for k, text in enumerate(texts)
        )
        return (
            f'<TextBlock ID="{rid}" HPOS="{x}" VPOS="{95 + dy}" WIDTH="{width}" '
            f'HEIGHT="{100 * len(texts)}">{lines}</TextBlock>'
        )

    blocks = "".join(
        block(f"B{c}", 50 + 500 * c, 400, texts) for c, texts in enumerate(columns)
    )
    return (
        f'<alto xmlns="{_NS}"><Layout><Page ID="P1" WIDTH="1000" HEIGHT="500">'
        f"<PrintSpace>{blocks}</PrintSpace></Page></Layout></alto>"
    )


def _registry() -> ModuleRegistry:
    registry = ModuleRegistry()
    register_default_modules(registry)
    return registry


def _campaign(
    tmp_path: Path,
    sources: dict[str, tuple[tuple[str, ...], ...]],
    *,
    truth: tuple[tuple[str, ...], ...] = _TRUTH,
    profile: str | None = None,
    metrics: tuple[str, ...] | None = None,
) -> tuple[Path, RunSpec]:
    """La chaîne G0 (l'ALTO source relu tel quel, aucun moteur) sur ``sources``,
    notée contre ``truth`` ; ``profile`` et ``metrics`` remplacent ceux de la
    vue ``structure`` quand ils sont donnés."""
    from PIL import Image

    folder = tmp_path / "corpus"
    folder.mkdir()
    for name, columns in sources.items():
        Image.new("L", (1000, 500), 255).save(folder / f"{name}.png")
        (folder / f"{name}.xml").write_text(_alto(columns, dy=8), encoding="utf-8")
        (folder / f"{name}.gt.xml").write_text(_alto(truth), encoding="utf-8")
    spec = plan_recipe_run(
        qc_corpus(folder).corpus,
        recipe_entries(("qc_g0",), directory=QC_RECIPES_DIR),
        run_id="qc",
        directory=QC_RECIPES_DIR,
    )
    update: dict[str, object] = {}
    if profile is not None:
        update["normalization_profile"] = profile
    if metrics is not None:
        update["metric_names"] = metrics
    if update:
        views = tuple(v.model_copy(update=update) for v in spec.evaluation.views)
        spec = spec.model_copy(
            update={"evaluation": spec.evaluation.model_copy(update={"views": views})}
        )
    result = run(
        spec,
        registry=_registry(),
        code_version="t",
        resume_store=ResumeStore(tmp_path / "cache"),
    )
    dump_run_result(result, tmp_path / "run.json")
    return tmp_path, spec


@pytest.fixture
def campaign(tmp_path: Path) -> tuple[Path, RunSpec]:
    """``p0`` a une substitution et une ligne perdue, ``p1`` est exacte."""
    sources = {"p0": (("LE MOT",), ("LE CIAL", "EST BLEU")), "p1": _TRUTH}
    return _campaign(tmp_path, sources)


def _build(root: Path, spec: RunSpec) -> str:
    return build_error_index(
        root / "run.json",
        spec,
        resume_dir=root / "cache",
        registry=_registry(),
        code_version="t",
    ).fingerprint


def test_a_layout_only_run_has_its_errors_at_their_place(
    campaign: tuple[Path, RunSpec],
) -> None:
    root, spec = campaign
    assert "cer" not in {m for v in spec.evaluation.views for m in v.metric_names}
    assert _build(root, spec) == _build(root, spec)  # G3
    path = root / "run.json"
    assert describe_index(path).metrics == {"structure": "reference_group_cer"}
    rows = search_occurrences(path, OccurrenceQuery()).rows
    assert [(r.document, r.kind, r.reference, r.hypothesis) for r in rows] == [
        ("p0", "deletion", "\nEN GRANDE", ""),
        ("p0", "substitution", "E", "A"),
    ]
    assert {r.metric for r in rows} == {"reference_group_cer"}
    groups = group_occurrences(path, OccurrenceQuery(), "confusion")
    assert groups.metrics == ("reference_group_cer",)
    assert sum(g.edits for g in groups.rows) == 11


def test_the_counts_fall_back_on_the_published_errors(
    campaign: tuple[Path, RunSpec],
) -> None:
    """G2 : S + D + I de chaque unité = les erreurs publiées ; un run qui en
    publie d'autres est refusé, et aucun index n'est écrit."""
    root, spec = campaign
    _build(root, spec)
    path = root / "run.json"
    published = {
        d.document_id: s.stat
        for d in load_run_result(path).documents
        for s in d.scores
        if s.metric == "reference_group_cer"
    }
    for unit in ErrorIndexStore(index_path_for(path)).units():
        stat = published[unit.document]
        assert isinstance(stat, ErrorCounts)
        assert unit.substitutions + unit.deletions + unit.insertions == stat.errors
        assert unit.reference_length == stat.reference_length
    index_path_for(path).unlink()
    data = json.loads(path.read_text(encoding="utf-8"))
    for document in data["documents"]:
        for score in document["scores"]:
            if score["metric"] == "reference_group_cer" and score["stat"]["errors"]:
                score["stat"]["errors"] -= 1
                score["value"] = (
                    score["stat"]["errors"] / (score["stat"]["reference_length"])
                )
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ErrorIndexError, match="contredirait le banc"):
        _build(root, spec)
    assert not index_path_for(path).exists()


def test_each_error_is_on_its_line_of_the_image(
    campaign: tuple[Path, RunSpec],
) -> None:
    root, spec = campaign
    _build(root, spec)
    path = root / "run.json"
    seen = document_errors(path, "p0")
    (unit,) = seen.units
    assert (seen.metric, unit.lines_on_image) == ("reference_group_cer", True)
    assert REGION_SEPARATOR.join(("LE MOT\nEN GRANDE", "LE CIEL\nEST BLEU")) == (
        unit.reference
    )
    for row in unit.occurrences:
        assert unit.reference[row.ref_start : row.ref_end] == row.reference
        assert unit.hypothesis[row.hyp_start : row.hyp_end] == row.hypothesis
    # La ligne perdue est la 2, pas celle qui la précède ; « CIEL » ouvre la colonne 2.
    assert [r.line for r in unit.occurrences] == [2, 3]
    box = line_box(path, "structure", unit.pipeline, "p0", 2)
    assert (round(box.left, 3), round(box.top, 3)) == (0.05, 0.4)


def test_the_metric_of_a_view_is_the_cer_then_the_one_of_the_triage(
    campaign: tuple[Path, RunSpec],
) -> None:
    _, spec = campaign
    assert indexed_metrics(spec) == {"structure": "reference_group_cer"}
    rule = TriageRule(
        view="structure",
        metric="reference_region_cer",
        kept="a",
        ideal="b",
        threshold=0.02,
        confidence=0.95,
    )
    triage = spec.evaluation.model_copy(update={"triage": rule})
    assert indexed_metrics(spec.model_copy(update={"evaluation": triage})) == {
        "structure": "reference_region_cer"
    }


def test_a_run_without_any_text_metric_is_refused_not_indexed_empty(
    campaign: tuple[Path, RunSpec],
) -> None:
    root, spec = campaign
    views = tuple(
        v.model_copy(update={"metric_names": ("reading_order_tau",)})
        for v in spec.evaluation.views
    )
    muet = spec.model_copy(
        update={"evaluation": spec.evaluation.model_copy(update={"views": views})}
    )
    # Ni texte, ni structure (D-427 : region_detection seule range des zones).
    with pytest.raises(ErrorIndexError, match="rien à ranger"):
        _build(root, muet)
    assert not index_path_for(root / "run.json").exists()


#: Une apostrophe droite dans la VT, typographique dans la sortie, et un vrai
#: écart (« CIAL ») : seul le premier est une convention.
_APOSTROPHE = (("L'HOMME", "EN GRANDE"), ("LE CIEL", "EST BLEU"))
#: ``line_identity_cer`` lit le même contexte, mais ne s'applique que sous
#: filiation vérifiée, que la chaîne G0 n'a pas.
_TEXT_METRICS = ("region_cer", "reference_region_cer", "reference_group_cer")


@pytest.mark.parametrize(
    ("profile", "errors"), [("flat_text", 2), ("flat_apostrophes", 1)]
)
def test_the_layout_texts_are_compared_under_the_view_profile(
    tmp_path: Path, profile: str, errors: int
) -> None:
    """Le profil que la vue déclare s'applique au texte des mises en page : le
    chiffre publié est celui de la convention que le résultat affiche (D-285)."""
    sources = {"p0": (("L\u2019HOMME", "EN GRANDE"), ("LE CIAL", "EST BLEU"))}
    root, _ = _campaign(
        tmp_path, sources, truth=_APOSTROPHE, profile=profile, metrics=_TEXT_METRICS
    )
    (document,) = load_run_result(root / "run.json").documents
    stats = {s.metric: s.stat for s in document.scores}
    for metric in _TEXT_METRICS:
        stat = stats[metric]
        assert isinstance(stat, ErrorCounts), metric
        assert stat.errors == errors, metric


def test_what_the_profile_folds_in_a_layout_is_indexed_apart(tmp_path: Path) -> None:
    """G4 en mise en page : la différence que le profil replie n'est pas comptée,
    elle est rangée à part, à sa ligne ; la vraie erreur reste à la sienne."""
    sources = {"p0": (("L\u2019HOMME", "EN GRANDE"), ("LE CIAL", "EST BLEU"))}
    root, spec = _campaign(
        tmp_path, sources, truth=_APOSTROPHE, profile="flat_apostrophes"
    )
    _build(root, spec)
    path = root / "run.json"
    counted = search_occurrences(path, OccurrenceQuery()).rows
    assert [(r.reference, r.hypothesis, r.line) for r in counted] == [("E", "A", 3)]
    folded = search_occurrences(path, OccurrenceQuery(tolerated=True)).rows
    assert [(r.reference, r.hypothesis, r.line) for r in folded] == [
        ("'", "\u2019", 1)
    ]
    assert all(r.rule == "profil flat_apostrophes" for r in folded)
    (unit,) = document_errors(path, "p0").units
    assert unit.lines_on_image
