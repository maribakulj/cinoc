"""K4 (D-451) : l'échelle de taux — une vue par échelon, repliée par une vraie
normalisation ; le dernier échelon est le profil qui replie tout ; un classement qui
change est signalé."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from cinoc.app import run
from cinoc.app.ladder import LadderError, check_ladders, expand_ladders
from cinoc.app.loader import RunSpecError, load_run_spec
from cinoc.app.metric_registry import metric_registry_for
from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.spec_coherence import SpecCoherenceError, check
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.protocol import ProtocolDefinition
from cinoc.evaluation.representations import view_profile
from cinoc.evaluation.result import RunResult
from cinoc.formats.text.normalization import NormalizationProfile
from cinoc.reports.ladder_views import rung_views, without_rungs
from cinoc.reports.renderer import default_report_renderer
from cinoc.reports.section import SectionContext
from cinoc.reports.sections._tables import global_ranking
from cinoc.reports.sections.ladder import LadderSection

#: A ne se trompe que sur l'apostrophe (3 fois) et une lettre ; B ne se trompe que
#: sur le s long (1 fois) et deux lettres. Strict : A 4, B 3 → B devant. Une fois
#: l'apostrophe repliée : A 1, B 3 → A devant. Une fois le s long replié : A 1, B 2.
TRUTH = {"d1": "l’un ſe tait", "d2": "l’ami se voit", "d3": "l’art se lit"}
READ = {
    "A": {"d1": "l'un ſe tait", "d2": "l'amo se voit", "d3": "l'art se lit"},
    "B": {"d1": "l’un se tait", "d2": "l’ami se voia", "d3": "l’art se lia"},
}
LADDER = ["apostrophe", "long_s"]


def _spec(
    tmp_path: Path,
    *,
    views: list[dict[str, Any]],
    transcription: dict[str, Any] | None = None,
    analyses: Any = None,
    truth: dict[str, str] = TRUTH,
    read: dict[str, dict[str, str]] = READ,
) -> RunSpec:
    documents = []
    for name, text in truth.items():
        (tmp_path / f"{name}.png").write_bytes(b"")
        (tmp_path / f"{name}.gt.txt").write_text(text, encoding="utf-8")
        for label, texts in read.items():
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
    corpus: dict[str, Any] = {"name": "essai", "documents": documents}
    if transcription is not None:
        corpus["transcription"] = transcription
    evaluation: dict[str, Any] = {"views": views}
    if analyses is not None:
        evaluation["analyses"] = analyses
    return RunSpec.model_validate(
        {
            "run_id": "essai",
            "corpus": corpus,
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
                for label in read
            ],
            "evaluation": evaluation,
            "adapter_kwargs": {
                f"precomputed:{label}": {"source_label": label} for label in read
            },
        }
    )


def _view(**extra: Any) -> dict[str, Any]:
    return {
        "name": "texte",
        "candidate_types": ["raw_text"],
        "normalization_profile": "flat_text",
        "metric_names": ["cer", "wer_words"],
        **extra,
    }


#: La même vue, au profil défini à la main : celui qui replie toute l'échelle.
FOLDED = _view(
    name="plein",
    normalization_profile="plein",
    custom_profile={"whitespace": "flat", "conventions": LADDER},
)


def _run(spec: RunSpec, tmp_path: Path) -> RunResult:
    registry = ModuleRegistry()
    register_default_modules(registry)
    return run(spec, registry=registry, code_version="t", paths_root=tmp_path)


@pytest.fixture(scope="module")
def ladder_run(tmp_path_factory: pytest.TempPathFactory) -> RunResult:
    tmp = tmp_path_factory.mktemp("ladder")
    spec = _spec(tmp, views=[_view(ladder=LADDER), FOLDED])
    return _run(spec, tmp)


def _rate(result: RunResult, view: str, pipeline: str, metric: str = "cer") -> float:
    entry = next(
        p for p in result.pipelines if p.view == view and p.pipeline == pipeline
    )
    score = next(s for s in result.principal_aggregate(entry) if s.metric == metric)
    assert score.value is not None
    return score.value


def _rungs(result: RunResult) -> list[str]:
    return [v.name for v in rung_views(result)]


def test_rungs_are_views_after_the_declared_ones(ladder_run: RunResult) -> None:
    names = [v.name for v in ladder_run.manifest.view_specs]
    assert names[:2] == ["texte", "plein"]
    assert _rungs(ladder_run) == [
        "texte + apostrophe (échelon 1)",
        "texte + long_s (échelon 2)",
    ]
    rungs = rung_views(ladder_run)
    assert [v.rung.conventions for v in rungs if v.rung] == [
        ("apostrophe",),
        ("apostrophe", "long_s"),
    ]
    # Un échelon ne note que ses taux.
    assert {v.metric_names for v in rungs} == {("cer", "wer_words")}
    # Aucun échelon n'a d'analyse hors comparaison, rangs et inférence.
    kinds = {
        a.payload.kind for a in ladder_run.analyses if a.view in set(_rungs(ladder_run))
    }
    assert kinds <= {"comparison", "rank_analyses", "paired_inference"}


def test_last_rung_is_the_profile_folding_every_convention(
    ladder_run: RunResult,
) -> None:
    last = _rungs(ladder_run)[-1]
    for pipeline in READ:
        for metric in ("cer", "wer_words"):
            assert _rate(ladder_run, last, pipeline, metric) == _rate(
                ladder_run, "plein", pipeline, metric
            )  # égalité exacte, pas une tolérance
    # Le profil de l'échelon est celui que la normalisation à la main bâtit.
    by_name = {v.name: v for v in ladder_run.manifest.view_specs}
    built = view_profile(by_name[last])
    by_hand = NormalizationProfile.from_declaration(
        "x", {"whitespace": "flat", "conventions": LADDER}
    )
    assert built is not None
    for text in TRUTH.values():
        assert built.normalize(text) == by_hand.normalize(text)
    assert built.diplomatic_table == by_hand.diplomatic_table


def test_rates_never_rise_when_a_convention_is_folded(ladder_run: RunResult) -> None:
    columns = ["texte", *_rungs(ladder_run)]
    for pipeline in READ:
        for metric in ("cer", "wer_words"):
            rates = [_rate(ladder_run, v, pipeline, metric) for v in columns]
            assert rates == sorted(rates, reverse=True)
    # Les nombres écrits à la main (4, 1, 1 éditions pour A ; 3, 3, 2 pour B).
    length = sum(len(t) for t in TRUTH.values())
    assert [_rate(ladder_run, v, "A", "cer") for v in columns] == pytest.approx(
        [4 / length, 1 / length, 1 / length]
    )
    assert [_rate(ladder_run, v, "B", "cer") for v in columns] == pytest.approx(
        [3 / length, 3 / length, 2 / length]
    )


def test_ranking_swap_is_published_and_flagged(ladder_run: RunResult) -> None:
    columns = ["texte", *_rungs(ladder_run)]
    rankings = [global_ranking(ladder_run, v, "cer") for v in columns]
    assert rankings == [("B", "A"), ("A", "B"), ("A", "B")]
    html = LadderSection().render(ladder_run, SectionContext(lang="en"))
    assert html is not None
    # Le CER change de classement ; le WER sans ponctuation (A devant B partout)
    # non.
    assert html.count("The ranking changes at this rung (+ apostrophe)") == 1
    assert "(+ long_s)" not in html
    fr = LadderSection().render(ladder_run, SectionContext(lang="fr"))
    assert fr is not None
    assert "Le classement change à cet échelon (+ apostrophe)" in fr
    assert "A : 2 → 1" in fr and "B : 1 → 2" in fr


def test_report_shows_rungs_only_in_their_section(ladder_run: RunResult) -> None:
    assert not any(
        v.rung for v in without_rungs(ladder_run).manifest.view_specs
    )
    assert {p.view for p in without_rungs(ladder_run).pipelines} == {"texte", "plein"}
    page = default_report_renderer().render(ladder_run)
    assert "Ce que coûte chaque convention" in page
    assert "+ apostrophe" in page and "(échelon 1)" not in page
    # key_measures, overview… ne font pas un bloc par échelon.
    assert "Mesures clés" in page


def test_protocol_is_stable_and_records_each_profile_by_content(
    tmp_path: Path,
) -> None:
    spec = _spec(tmp_path, views=[_view(ladder=LADDER)])
    expanded = expand_ladders(spec)
    assert expand_ladders(expanded) == expanded  # idempotente
    assert expand_ladders(spec) == expanded
    registry = metric_registry_for(expanded)
    first = ProtocolDefinition.of(expanded.evaluation, registry)
    second = ProtocolDefinition.of(expand_ladders(spec).evaluation, registry)
    assert first.digest == second.digest
    profile = first.profiles["flat_text+apostrophe+long_s"]
    assert profile is not None
    table = profile["diplomatic_table"]
    assert (table["’"], table["ſ"]) == ("'", "s")
    # Une autre échelle, un autre protocole.
    shorter = _spec(tmp_path, views=[_view(ladder=["apostrophe"])])
    other = ProtocolDefinition.of(expand_ladders(shorter).evaluation, registry)
    assert other.digest != first.digest


def test_ladder_absent_changes_nothing(tmp_path: Path) -> None:
    spec = _spec(tmp_path, views=[_view()])
    assert expand_ladders(spec) is spec
    assert "ladder" not in spec.evaluation.views[0].model_dump(mode="json")
    off = _spec(tmp_path, views=[_view(ladder=[])], transcription={
        "conventions": {"apostrophe": "’"}
    })
    assert expand_ladders(off) is off


def test_default_ladder_follows_the_declared_conventions(tmp_path: Path) -> None:
    spec = _spec(
        tmp_path,
        views=[_view(), _view(name="autre")],
        transcription={"conventions": {"apostrophe": "’", "long_s": "ſ"}},
    )
    names = [v.name for v in expand_ladders(spec).evaluation.views]
    # La première vue texte seulement.
    assert names == [
        "texte",
        "autre",
        "texte + apostrophe (échelon 1)",
        "texte + long_s (échelon 2)",
    ]


@pytest.mark.parametrize(
    ("ladder", "message"),
    [
        (["apostrophe", "inconnue"], "inconnue"),
        (["apostrophe", "long_s", "apostrophe"], "répétée"),
    ],
)
def test_invalid_ladder_is_refused_with_a_typed_error(
    tmp_path: Path, ladder: list[str], message: str
) -> None:
    spec = _spec(tmp_path, views=[_view(ladder=ladder)])
    with pytest.raises(LadderError, match=message):
        check_ladders(spec)
    with pytest.raises(SpecCoherenceError, match=message):
        check(spec)


def test_raw_view_has_no_ladder(tmp_path: Path) -> None:
    spec = _spec(
        tmp_path, views=[_view(normalization_profile=None, ladder=["apostrophe"])]
    )
    with pytest.raises(LadderError, match="brute"):
        expand_ladders(spec)


def test_conflicting_profile_is_refused(tmp_path: Path) -> None:
    # Un profil défini par la vue qui replie « ’ » vers autre chose que la convention.
    spec = _spec(
        tmp_path,
        views=[
            _view(
                normalization_profile="mien",
                custom_profile={"diplomatic_table": {"’": "x"}},
                ladder=["apostrophe"],
            )
        ],
    )
    with pytest.raises(LadderError, match="échelon 1"):
        expand_ladders(spec)


def test_loading_a_spec_file_refuses_an_unknown_convention(tmp_path: Path) -> None:
    import yaml

    spec = _spec(tmp_path, views=[_view(ladder=["apostrophe", "nope"])])
    path = tmp_path / "run.yaml"
    path.write_text(yaml.safe_dump(spec.model_dump(mode="json")), encoding="utf-8")
    with pytest.raises(RunSpecError, match="nope"):
        load_run_spec(path)
    good = _spec(tmp_path, views=[_view(ladder=LADDER)])
    path.write_text(yaml.safe_dump(good.model_dump(mode="json")), encoding="utf-8")
    assert load_run_spec(path).evaluation.views[0].ladder == tuple(LADDER)


def test_detailed_mode_still_gives_rungs_only_their_rates(tmp_path: Path) -> None:
    spec = _spec(tmp_path, views=[_view(ladder=["apostrophe"])], analyses="toutes")
    result = _run(spec, tmp_path)
    rung = _rungs(result)
    assert rung == ["texte + apostrophe (échelon 1)"]
    kinds = {a.payload.kind for a in result.analyses if a.view in rung}
    assert not kinds & {"diagnostics", "taxonomy", "word_errors", "sign_inventory"}
    assert {a.payload.kind for a in result.analyses if a.view == "texte"} >= {
        "taxonomy"
    }
