"""Sections « parts d'erreurs » et « profil de risque » : cas écrits à la main, FR/EN,
déterminisme, absence sans analyse, place dans le rapport, fiches du glossaire."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cinoc.domain.run import RunManifest
from cinoc.evaluation.analysis import (
    Analysis,
    ErrorSharesPayload,
    ErrorTypeCount,
    ErrorTypeInfo,
    PipelineErrorShares,
)
from cinoc.evaluation.result import RunResult
from cinoc.reports.glossary import load_glossary
from cinoc.reports.renderer import default_report_renderer
from cinoc.reports.section import SectionContext
from cinoc.reports.sections.error_shares import ErrorSharesSection
from cinoc.reports.sections.risk_profile import RiskProfileSection

FIXED = datetime(2026, 1, 1, tzinfo=UTC)

#: (type, nature, libellé FR, libellé EN)
_TYPES = (
    ("replaced_word", "error", "mot remplacé", "word replaced"),
    ("digit", "error", "chiffre faux", "wrong digit"),
    ("text_replaced", "error", "texte remplacé", "text replaced"),
    ("passage_lost", "error", "passage perdu", "passage lost"),
    ("dash", "convention", "tiret de forme différente", "dash of another form"),
)


def _entry(
    pipeline: str, truncated: int, **counts: tuple[int, int]
) -> PipelineErrorShares:
    """``counts`` : type → (occurrences, éditions) ; 20 000 caractères de VT."""
    return PipelineErrorShares(
        pipeline=pipeline,
        documents=10,
        reference_length=20_000,
        edits=sum(edits for _, edits in counts.values()),
        truncated_documents=truncated,
        types=tuple(
            ErrorTypeCount(error_type=t, occurrences=o, edits=e)
            for t, (o, e) in sorted(counts.items(), key=lambda i: (-i[1][1], i[0]))
        ),
    )


def _result(reference: str | None = "ocr") -> RunResult:
    payload = ErrorSharesPayload(
        metric="cer",
        types_digest="a" * 64,
        truncation_threshold=0.5,
        reference_pipeline=reference,
        types=tuple(
            ErrorTypeInfo(error_type=t, nature=n, label_fr=fr, label_en=en)  # type: ignore[arg-type]
            for t, n, fr, en in _TYPES
        ),
        pipelines=(
            _entry(
                "llm",
                2,
                replaced_word=(5, 10),
                digit=(3, 4),
                text_replaced=(2, 12),
                dash=(4, 4),
            ),
            _entry("ocr", 0, replaced_word=(1, 2), digit=(3, 4), passage_lost=(1, 30)),
        ),
    )
    manifest = RunManifest(
        run_id="r",
        corpus_name="c",
        n_documents=10,
        code_version="1.0",
        started_at=FIXED,
        completed_at=FIXED,
    )
    return RunResult(
        manifest=manifest,
        analyses=(Analysis(scope="corpus", view="text", payload=payload),),
    )


def test_shares_table_gives_the_rate_the_natures_and_the_rate_without_conventions() -> (
    None
):
    html = ErrorSharesSection().render(_result(), SectionContext(lang="fr"))
    assert html is not None
    assert "Ce que pèsent les conventions dans le taux" in html
    # llm : 30 éditions sur 20 000 caractères = 0,15 % ; les 4 de convention en
    # font 0,02 % ; sans elles, 26 / 20 000 = 0,13 %.
    assert "0,15 %" in html
    assert "0,02 %" in html
    assert "<strong>0,13 %</strong>" in html
    # ocr : 36 éditions = 0,18 %, aucune convention : le taux sans conventions est
    # le même chiffre : le taux, la part des lectures fausses, le taux sans
    # conventions (trois cellules).
    assert html.count("0,18 %") == 3
    assert "tiret de forme différente" in html and "<code>dash</code>" in html
    assert "convention d'écriture" in html and "lecture fausse" in html


def test_shares_table_renders_in_english_with_dot_decimals() -> None:
    html = ErrorSharesSection().render(_result(), SectionContext(lang="en"))
    assert html is not None
    assert "What conventions weigh in the rate" in html
    assert "writing convention" in html and "misreading" in html
    assert "dash of another form" in html
    assert "0.02 %" in html and "0,02" not in html


def test_risk_profile_gives_the_rates_per_10000_characters() -> None:
    html = RiskProfileSection().render(_result(), SectionContext(lang="fr"))
    assert html is not None
    assert "Profil de risque" in html
    # 20 000 caractères : le taux pour 10 000 est la moitié des occurrences.
    assert "2,5 " in html  # llm, mots remplacés : 5 occurrences
    assert "0,5" in html  # ocr, mots remplacés : 1 occurrence
    assert "×5,0" in html  # llm contre la référence ocr
    assert "×1,0" in html  # chiffres : 1,5 contre 1,5
    assert "réf. 0" in html  # texte remplacé : 0 chez la référence
    assert "(référence)" in html
    # sorties tronquées : 2 documents sur 10 pour llm, sous 50 % des caractères.
    assert '<td class="num-cell flagged">2 <span class="muted">/ 10</span></td>' in html
    assert "50 %" in html
    # la référence passe en tête.
    assert html.index("ocr") < html.index("llm")


def test_risk_profile_without_a_reference_pipeline_has_no_ratio() -> None:
    html = RiskProfileSection().render(_result(None), SectionContext(lang="en"))
    assert html is not None
    assert "×" not in html and "(reference)" not in html
    assert "2.5" in html and "per 10,000" in html


def test_sections_are_deterministic_and_absent_without_the_analysis() -> None:
    for section in (ErrorSharesSection(), RiskProfileSection()):
        ctx = SectionContext(lang="fr")
        assert section.render(_result(), ctx) == section.render(_result(), ctx)
        empty = RunResult(manifest=_result().manifest)
        assert section.render(empty, SectionContext()) is None


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_report_places_both_sections_after_the_key_measures(lang: str) -> None:
    html = default_report_renderer().render(_result(), lang=lang)
    shares = html.index('id="r-error_shares"')
    risk = html.index('id="r-risk_profile"')
    assert shares < risk
    # le glossaire porte leurs fiches.
    gloss = load_glossary(lang)
    for name in ("error_shares", "risk_profile"):
        assert gloss[name]["title"] in html.replace("&#x27;", "'").replace("&amp;", "&")


def test_neither_section_appears_without_the_analysis() -> None:
    html = default_report_renderer().render(RunResult(manifest=_result().manifest))
    assert 'id="r-error_shares"' not in html and 'id="r-risk_profile"' not in html


def test_units_scored_as_an_empty_page_are_shown_apart() -> None:
    result = _result()
    payload = result.analyses[0].payload
    assert isinstance(payload, ErrorSharesPayload)
    llm, ocr = payload.pipelines
    marked = payload.model_copy(
        update={
            "pipelines": (llm.model_copy(update={"missing_documents": 2}), ocr),
        }
    )
    other = result.model_copy(
        update={
            "analyses": (result.analyses[0].model_copy(update={"payload": marked}),)
        }
    )
    html = ErrorSharesSection().render(other, SectionContext(lang="fr"))
    assert html is not None and ">+2</span>" in html
    assert ">+0<" not in html


def test_the_types_of_a_pipeline_must_add_up_to_its_edits() -> None:
    with pytest.raises(ValueError, match="ne somment pas"):
        PipelineErrorShares(
            pipeline="x",
            documents=1,
            reference_length=100,
            edits=5,
            truncated_documents=0,
            types=(ErrorTypeCount(error_type="digit", occurrences=1, edits=4),),
        )


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_a_grapheme_view_excluded_from_the_shares_says_why(lang: str) -> None:
    """Pas d'omission silencieuse (D-455) : la vue exclue écrit la raison et le
    remède, dans les deux sections."""
    excluded = ErrorSharesPayload(
        metric="cer",
        types_digest="abc123def456",
        truncation_threshold=0.5,
        excluded="grapheme",
    )
    result = RunResult(
        manifest=_result().manifest,
        analyses=(Analysis(scope="corpus", view="text", payload=excluded),),
    )
    for section in (ErrorSharesSection(), RiskProfileSection()):
        html = section.render(result, SectionContext(lang=lang))
        assert html is not None
        assert "character_unit: codepoint" in html
        assert ("graphèmes" if lang == "fr" else "graphemes") in html
        assert "<table" not in html
    again = ErrorSharesPayload.model_validate_json(excluded.model_dump_json())
    assert again == excluded
    with pytest.raises(ValueError, match="pipelines"):
        ErrorSharesPayload(metric="cer", types_digest="x", truncation_threshold=0.5)
