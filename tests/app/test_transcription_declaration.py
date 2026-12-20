"""K3b (D-450) : la vérité terrain déclare ses conventions et son producteur ; une
vue définit son profil en données."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from cinoc.app.loader import RunSpecError, load_run_spec
from cinoc.app.spec_coherence import (
    SpecCoherenceError,
    check,
    producer_notes,
)
from cinoc.domain.corpus import CorpusSpec, TranscriptionDeclaration
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.run import RunManifest
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.analysis import (
    Analysis,
    PipelineSign,
    SignInventoryPayload,
    SignRow,
)
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.producer import producer_matches
from cinoc.evaluation.protocol import ProtocolDefinition
from cinoc.evaluation.registry import MetricRegistry
from cinoc.evaluation.representations import prepare_text, view_profile
from cinoc.evaluation.result import MetricScore, PipelineResult, RunResult
from cinoc.evaluation.sign_inventory import declaration_status
from cinoc.formats.text import NORMALIZATION_PROFILES
from cinoc.formats.text.normalization import BUILTIN_PROFILE_CONVENTIONS
from cinoc.reports.section import SectionContext
from cinoc.reports.sections.key_measures import KeyMeasuresSection
from cinoc.reports.sections.sign_inventory import SignInventorySection

FIXED = datetime(2026, 1, 1, tzinfo=UTC)


def _spec(
    transcription: dict[str, Any] | None = None,
    *,
    adapters: tuple[str, ...] = ("mistral_ocr", "tesseract:fra"),
    kwargs: dict[str, dict[str, Any]] | None = None,
    views: list[dict[str, Any]] | None = None,
) -> RunSpec:
    corpus: dict[str, Any] = {
        "name": "c",
        "documents": [{"id": "d", "image_uri": "a.png", "ground_truths": []}],
    }
    if transcription is not None:
        corpus["transcription"] = transcription
    return RunSpec.model_validate(
        {
            "run_id": "r",
            "corpus": corpus,
            "pipelines": [
                {
                    "name": f"p{i}",
                    "initial_inputs": ["image"],
                    "steps": [
                        {
                            "id": "ocr",
                            "kind": "ocr",
                            "adapter_name": adapter,
                            "input_types": ["image"],
                            "output_types": ["raw_text"],
                        }
                    ],
                }
                for i, adapter in enumerate(adapters)
            ],
            "evaluation": {
                "views": views
                or [{"name": "v", "candidate_types": ["raw_text"]}]
            },
            "adapter_kwargs": kwargs or {},
        }
    )


# --- la déclaration du corpus ------------------------------------------------


def test_declaration_is_read_and_absent_when_undeclared() -> None:
    declared = _spec(
        {
            "level": "ocrd-2",
            "conventions": {"apostrophe": "’"},
            "no_space_before": ";:!?",
            "producer": {
                "kind": "model",
                "name": "mistral-5-flash",
                "family": "mistral",
            },
        }
    )
    assert declared.corpus.transcription is not None
    assert declared.corpus.transcription.conventions == {"apostrophe": "’"}
    check(declared)  # ids et formes valides
    # Sans déclaration, le champ n'est pas au JSON : le corpus garde son empreinte.
    assert "transcription" not in _spec().corpus.model_dump(mode="json")
    assert "transcription" in declared.corpus.model_dump(mode="json")


def test_unknown_convention_id_is_refused_with_a_clear_message() -> None:
    spec = _spec({"conventions": {"apostrophes": "’"}})
    with pytest.raises(SpecCoherenceError, match="convention inconnue.*apostrophes"):
        check(spec)


def test_form_outside_the_convention_is_refused() -> None:
    spec = _spec({"conventions": {"apostrophe": "ſ"}})
    with pytest.raises(SpecCoherenceError, match="apostrophe.*formes admises"):
        check(spec)


def test_canonical_form_is_accepted() -> None:
    check(_spec({"conventions": {"apostrophe": "'"}}))


def test_no_space_before_only_names_tracked_signs() -> None:
    with pytest.raises(SpecCoherenceError, match="no_space_before"):
        check(_spec({"no_space_before": ";x"}))


def test_loader_refuses_an_unknown_convention(tmp_path: Any) -> None:
    path = tmp_path / "spec.yaml"
    path.write_text(
        "run_id: r\n"
        "corpus:\n  name: c\n  documents: []\n"
        "  transcription:\n    conventions: {nope: x}\n"
        "pipelines:\n  - name: p\n    initial_inputs: [image]\n    steps:\n"
        "      - {id: o, kind: ocr, adapter_name: a, input_types: [image],"
        " output_types: [raw_text]}\n"
        "evaluation:\n  views: []\n",
        encoding="utf-8",
    )
    with pytest.raises(RunSpecError, match="convention inconnue"):
        load_run_spec(path)


def test_extra_keys_and_short_producer_names_are_refused() -> None:
    with pytest.raises(ValueError):
        TranscriptionDeclaration.model_validate({"niveau": "ocrd-1"})
    with pytest.raises(ValueError):
        TranscriptionDeclaration.model_validate(
            {"producer": {"kind": "model", "name": "ai"}}
        )


# --- l'inventaire des signes confronte la déclaration -------------------------


def _row(sign: str, reference: int) -> SignRow:
    return SignRow(
        sign=sign,
        reference_count=reference,
        reference_documents=min(reference, 30),
        verdict="one",
        pipelines=(PipelineSign(pipeline="p", count=0, documents=0, flagged=True),),
    )


def test_declared_is_not_a_question_and_a_contradiction_is_flagged() -> None:
    declared = TranscriptionDeclaration.model_validate(
        {"conventions": {"apostrophe": "’"}, "no_space_before": ";"}
    )
    # La VT écrit ’ (déclaré) : attendu. Elle n'écrit pas ' : attendu.
    assert declaration_status(_row("’", 6693), declared) == "declared"
    assert declaration_status(_row("'", 0), declared) == "declared"
    # La VT écrit en fait ' en masse alors qu'elle déclare ’ : contredite.
    assert declaration_status(_row("'", 400), declared) == "contradicted"
    # La VT déclare ’ mais ne l'écrit pas : contredite.
    assert declaration_status(_row("’", 0), declared) == "contradicted"
    # « jamais d'espace avant ; » : tenu, puis contredit.
    assert declaration_status(_row("␣;", 0), declared) == "declared"
    assert declaration_status(_row("␣;", 300), declared) == "contradicted"
    # Un signe que la déclaration ne couvre pas reste une question ouverte.
    assert declaration_status(_row("—", 900), declared) is None
    assert declaration_status(_row("␣:", 0), declared) is None
    assert declaration_status(_row("’", 6693), None) is None


def _inventory_result(transcription: dict[str, Any] | None) -> RunResult:
    rows = (_row("’", 6693), _row("—", 900), _row("'", 400))
    payload = SignInventoryPayload(
        min_count=20,
        min_documents=10,
        ratio=8.0,
        n_documents=820,
        n_flagged=3,
        pipelines=("p",),
        signs=rows,
    )
    corpus = CorpusSpec(
        name="c",
        transcription=(
            None
            if transcription is None
            else TranscriptionDeclaration.model_validate(transcription)
        ),
    )
    manifest = RunManifest(
        run_id="r",
        corpus_name="c",
        n_documents=820,
        code_version="1.0",
        started_at=FIXED,
        completed_at=FIXED,
        corpus=corpus,
    )
    return RunResult(
        manifest=manifest,
        analyses=(Analysis(scope="corpus", view="text", payload=payload),),
    )


def test_sign_inventory_section_shows_declarations() -> None:
    html = SignInventorySection().render(
        _inventory_result({"conventions": {"apostrophe": "’"}}),
        SectionContext(lang="fr"),
    )
    assert html is not None
    assert html.count("convention déclarée") >= 1
    assert "déclaration contredite" in html  # ' écrit 400 fois par la VT
    en = SignInventorySection().render(
        _inventory_result({"conventions": {"apostrophe": "’"}}),
        SectionContext(lang="en"),
    )
    assert en is not None
    assert "declared convention" in en and "declaration contradicted" in en


def test_sign_inventory_section_unchanged_without_declaration() -> None:
    html = SignInventorySection().render(
        _inventory_result(None), SectionContext(lang="fr")
    )
    assert html is not None
    assert "déclarée" not in html and "contredite" not in html


# --- le producteur ------------------------------------------------------------

PRODUCER = {"kind": "model", "name": "mistral-5-flash", "family": "mistral"}


def test_producer_matches_adapter_by_family_and_model_by_name() -> None:
    spec = _spec(
        {"producer": PRODUCER},
        adapters=("mistral_ocr", "vlm:gemini", "tesseract:fra", "openai:vlm"),
        kwargs={"openai:vlm": {"model": "Mistral-5-Flash-2606"}},
    )
    found = {
        m.pipeline: m
        for m in producer_matches(
            spec.corpus.transcription, spec.pipelines, spec.adapter_kwargs
        )
    }
    assert set(found) == {"p0", "p3"}
    assert found["p0"].declared == "mistral" and found["p0"].found_in == "mistral_ocr"
    assert found["p3"].declared == "mistral-5-flash"
    assert found["p3"].found_in == "Mistral-5-Flash-2606"


def test_no_warning_without_match_without_producer_or_for_a_human() -> None:
    other = _spec({"producer": PRODUCER}, adapters=("tesseract:fra", "kraken"))
    assert producer_notes(other) == ()
    assert producer_notes(_spec()) == ()
    human = _spec(
        {"producer": {"kind": "human", "name": "mistral"}}, adapters=("mistral_ocr",)
    )
    assert producer_notes(human) == ()


def test_check_note_names_the_pipeline() -> None:
    notes = producer_notes(_spec({"producer": PRODUCER}))
    assert len(notes) == 1
    assert "'p0'" in notes[0] and "avantagé par construction" in notes[0]


def test_report_shows_the_warning_next_to_the_scores() -> None:
    spec = _spec({"producer": PRODUCER})
    pipes = tuple(
        PipelineResult(
            line_outcomes_status=None,
            pipeline=p.name,
            view="v",
            conditional_aggregate=(MetricScore(metric="cer", value=0.1, support=900),),
        )
        for p in spec.pipelines
    )
    manifest = RunManifest(
        run_id="r",
        corpus_name="c",
        n_documents=1,
        code_version="1.0",
        started_at=FIXED,
        completed_at=FIXED,
        pipeline_specs=spec.pipelines,
        adapter_kwargs=dict(spec.adapter_kwargs),
        corpus=spec.corpus,
    )
    result = RunResult(manifest=manifest, pipelines=pipes)
    html = KeyMeasuresSection().render(result, SectionContext(lang="fr"))
    assert html is not None
    assert "avantagé par construction" in html and "⚠" in html
    assert "<strong>p0</strong> emploie" in html and "<strong>p1</strong>" not in html
    en = KeyMeasuresSection().render(result, SectionContext(lang="en"))
    assert en is not None and "advantaged by construction" in en
    undeclared = result.model_copy(
        update={
            "manifest": manifest.model_copy(update={"corpus": _spec().corpus}),
        }
    )
    plain = KeyMeasuresSection().render(undeclared, SectionContext(lang="fr"))
    assert plain is not None and "avantagé" not in plain and "⚠" not in plain


# --- un profil défini par la vue ----------------------------------------------

INLINE = {
    "conventions": ["apostrophe", "dash"],
    "whitespace": "flat",
    "description": "apostrophes et tirets d'un corpus",
}


def _view(**fields: Any) -> EvaluationView:
    return EvaluationView(
        name="v",
        candidate_types=frozenset({"raw_text"}),  # type: ignore[arg-type]
        **fields,
    )


def test_inline_profile_normalises_as_declared() -> None:
    view = _view(normalization_profile="mon_corpus", custom_profile=INLINE)
    assert prepare_text("l’an  ¬ x", view) == "l'an - x"
    profile = view_profile(view)
    assert profile is not None and profile.name == "mon_corpus"


def test_inline_profile_equals_the_builtin_with_the_same_content() -> None:
    builtin = NORMALIZATION_PROFILES["flat_apostrophes"]
    definition = {
        "conventions": list(BUILTIN_PROFILE_CONVENTIONS["flat_apostrophes"]),
        **{
            k: v
            for k, v in builtin.as_dict().items()
            if k not in {"name", "diplomatic_table"}
        },
    }
    inline = view_profile(
        _view(normalization_profile="copie", custom_profile=definition)
    )
    assert inline is not None
    assert {**inline.as_dict(), "name": "x"} == {**builtin.as_dict(), "name": "x"}
    for text in ("l’homme", "ſ ’ ¬ \n a", "plain"):
        assert inline.normalize(text) == builtin.normalize(text)


def test_inline_profile_is_in_the_protocol_and_its_definition_is_stable() -> None:
    def digest(view: EvaluationView) -> ProtocolDefinition:
        return ProtocolDefinition.of(EvaluationSpec(views=(view,)), MetricRegistry())

    a = digest(_view(normalization_profile="mon_corpus", custom_profile=INLINE))
    b = digest(_view(normalization_profile="mon_corpus", custom_profile=dict(INLINE)))
    assert a.digest == b.digest and a.profiles == b.profiles
    # La table développée est enregistrée : le contenu, pas seulement le nom.
    assert a.profiles["mon_corpus"] is not None
    assert a.profiles["mon_corpus"]["diplomatic_table"]["’"] == "'"
    # Changer une convention change la définition.
    changed = digest(
        _view(
            normalization_profile="mon_corpus",
            custom_profile={**INLINE, "conventions": ["apostrophe"]},
        )
    )
    assert changed.digest != a.digest


def test_inline_profile_errors_are_typed_and_early() -> None:
    with pytest.raises(EvaluationError, match="intégré"):
        view_profile(_view(normalization_profile="flat_text", custom_profile=INLINE))
    with pytest.raises(EvaluationError, match="convention inconnue"):
        view_profile(
            _view(normalization_profile="x", custom_profile={"conventions": ["nope"]})
        )
    with pytest.raises(EvaluationError, match="définition invalide"):
        view_profile(_view(normalization_profile="x", custom_profile={"typo": 1}))
    bad = _spec(
        views=[
            {
                "name": "v",
                "candidate_types": ["raw_text"],
                "normalization_profile": "x",
                "custom_profile": {"conventions": ["nope"]},
            }
        ]
    )
    with pytest.raises(SpecCoherenceError, match="vue 'v'"):
        check(bad)


def test_two_views_cannot_define_one_name_differently() -> None:
    views = [
        {
            "name": f"v{i}",
            "candidate_types": ["raw_text"],
            "normalization_profile": "mon_corpus",
            "custom_profile": {"conventions": [conv]},
        }
        for i, conv in enumerate(["apostrophe", "dash"])
    ]
    with pytest.raises(SpecCoherenceError, match="défini autrement"):
        check(_spec(views=views))


def test_view_without_inline_profile_serialises_as_before() -> None:
    assert "custom_profile" not in _view().model_dump(mode="json")
    assert "custom_profile" in _view(
        normalization_profile="x", custom_profile=INLINE
    ).model_dump(mode="json")
