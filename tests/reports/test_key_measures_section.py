"""Section Mesures clés : scores standard triables + l'hypothèse principale
déclarée + l'analyse de rangs du CER, **sans verdict** (aucun gagnant déclaré)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cinoc.domain.evaluation import Hypothesis
from cinoc.domain.run import RunManifest
from cinoc.evaluation.analysis import (
    Analysis,
    PairedInferencePayload,
    RankAnalysesPayload,
)
from cinoc.evaluation.inference_payloads import (
    InferenceFamily,
    NemenyiPair,
    PairedInferenceRow,
    PipelineMeanRank,
    RankAnalysisRow,
)
from cinoc.evaluation.result import MetricScore, PipelineResult, RunResult
from cinoc.reports.section import Section, SectionContext
from cinoc.reports.sections.key_measures import KeyMeasuresSection
from tests.adversarial._contrat import etiquette_exploratoire, verdicts

FIXED = datetime(2026, 1, 1, tzinfo=UTC)


def _pipe(name: str, cer: float) -> PipelineResult:
    return PipelineResult(
        line_outcomes_status=None,
        pipeline=name, view="text",
        conditional_aggregate=(
            MetricScore(metric="cer", value=cer, support=900),
            MetricScore(metric="wer", value=round(cer * 2, 4), support=160),
            MetricScore(metric="char_accuracy", value=round(1 - cer, 4), support=900),
            MetricScore(metric="mer", value=round(cer * 1.9, 4), support=160),
        ),
    )


def _wilcoxon(p: float, n: int = 20) -> RankAnalysisRow:
    return RankAnalysisRow(
        metric="cer",
        test="wilcoxon",
        pipelines=("tesseract", "pero"),
        p=p,
        n_documents=n,
        n_nonzero=n,
        mean_ranks=(
            PipelineMeanRank(pipeline="pero", mean_rank=1.1),
            PipelineMeanRank(pipeline="tesseract", mean_rank=1.9),
        ),
    )


def _declared_row(**update: object) -> PairedInferenceRow:
    base: dict[str, object] = {
        "metric": "cer",
        "estimand": "micro",
        "pair": ("pero", "tesseract"),
        "delta": -0.025,
        "status": "confirmatory",
        "p": 0.002,
        "p_holm": 0.002,
        "ci_low": -0.04,
        "ci_high": -0.01,
        "unit": "document",
        "n_units": 20,
        "n_nonzero": 20,
        "n_eff_ref": 18.0,
        "family": "primary",
    }
    return PairedInferenceRow(**(base | update))  # type: ignore[arg-type]


def _result(
    *,
    rank: RankAnalysisRow | None = None,
    declared: PairedInferenceRow | None = None,
) -> RunResult:
    manifest = RunManifest(
        run_id="r", corpus_name="c", n_documents=20, code_version="1.0",
        started_at=FIXED, completed_at=FIXED,
    )
    pipes = (_pipe("tesseract", 0.07), _pipe("pero", 0.045))
    analyses: list[Analysis] = []
    if rank is not None:
        analyses.append(
            Analysis(
                scope="corpus", view="text", payload=RankAnalysesPayload(rows=(rank,))
            )
        )
    if declared is not None:
        member = Hypothesis(
            view="text", metric="cer", estimand="micro", pair=declared.pair
        )
        analyses.append(
            Analysis(
                scope="corpus",
                view="text",
                payload=PairedInferencePayload(
                    alpha=0.05,
                    rows=(declared,),
                    families=(
                        InferenceFamily(
                            role="primary", m=1, n0_required=6, members=(member,)
                        ),
                    ),
                ),
            )
        )
    return RunResult(manifest=manifest, pipelines=pipes, analyses=tuple(analyses))


def test_satisfies_protocol_and_gated_on_cer() -> None:
    section = KeyMeasuresSection()
    assert isinstance(section, Section) and section.name == "key_measures"
    assert section.requires == ("cer",)


def test_neutral_standard_scores_table_sortable_with_direction() -> None:
    html = KeyMeasuresSection().render(_result(), SectionContext())
    assert html is not None
    assert "Mesures clés" in html
    assert 'class="data sortable"' in html  # triable par colonne
    assert "CER ↓" in html and "WER ↓" in html  # plus bas = meilleur
    assert "↑" in html  # exactitude : plus haut = meilleur
    # AUCUN verdict : ni colonne « Meilleur pipeline », ni badge verdict (les
    # artefacts de l'ex-« Synthèse »). La caption affirme « aucun gagnant déclaré ».
    assert "Meilleur pipeline" not in html and "Best pipeline" not in html
    assert "sig-badge" not in html
    assert "Aucun gagnant" in html  # neutralité affirmée
    # mer masqué de l'affichage (pas d'en-tête « MER » ; redondant avec WER).
    assert ">MER " not in html and ">MER<" not in html


def test_no_dot_plot_and_no_marginal_interval() -> None:
    """Aucune procédure d'IC marginal n'est validée (§ 6.3, R4) : le dot plot à
    moustaches d'IC par moteur est retiré, avec sa légende."""
    html = KeyMeasuresSection().render(
        _result(rank=_wilcoxon(0.002), declared=_declared_row()), SectionContext()
    )
    assert html is not None
    assert "dot-svg" not in html and "bootstrap" not in html.lower()


@pytest.mark.tranche("I")
def test_the_declared_main_hypothesis_is_written_as_published() -> None:
    html = KeyMeasuresSection().render(
        _result(declared=_declared_row()), SectionContext()
    )
    assert html is not None
    assert "Hypothèse principale" in html
    assert "Δ = -0,0250" in html and "p = 0,0020" in html
    assert "corrigée de Holm (famille principale) : 0,0020" in html
    assert "IC 95 % [-0,0400 ; -0,0100]" in html
    assert "20 unités, 20 à différence non nulle, n₀ requis 6" in html
    assert "confirmatoire (famille principale)" in html
    assert not verdicts(html)
    en = KeyMeasuresSection().render(
        _result(declared=_declared_row()), SectionContext(lang="en")
    )
    assert en is not None
    assert "Main hypothesis" in en and "Holm-corrected (primary family): 0.0020" in en
    assert not verdicts(en)


@pytest.mark.tranche("I")
def test_without_a_declared_hypothesis_no_confirmatory_inference_is_claimed() -> None:
    html = KeyMeasuresSection().render(_result(rank=_wilcoxon(0.5)), SectionContext())
    assert html is not None
    assert "aucune hypothèse principale déclarée sur cette vue" in html
    assert "Holm" not in html


@pytest.mark.tranche("I")
def test_a_not_estimable_main_hypothesis_keeps_its_point_delta() -> None:
    row = _declared_row(
        metric="mer", status="not_estimable", reason="hypothesis_denominator",
        p=None, p_holm=None, ci_low=None, ci_high=None, n_nonzero=None,
    )
    html = KeyMeasuresSection().render(_result(declared=row), SectionContext())
    assert html is not None
    assert "Δ = -0,0250 — non estimable" in html
    assert "aucune procédure validée" in html


def test_rank_analysis_as_neutral_fact_wilcoxon() -> None:
    # k=2 → Wilcoxon : le RÉSULTAT DE L'ANALYSE est un fait, pas un gagnant.
    html = KeyMeasuresSection().render(_result(rank=_wilcoxon(0.002)), SectionContext())
    assert html is not None
    assert "Wilcoxon signé-rangs" in html and "p = 0,0020" in html
    # Rév. 7 : la phrase donne la p comme nombre, sans qualifier la différence de
    # « significative » ; l'analyse est étiquetée exploratoire (non déclarée) et
    # n'est pas corrigée (Holm ne porte que sur la famille déclarée).
    assert not verdicts(html)
    assert etiquette_exploratoire(html)
    assert "non corrigée" in html and "Holm sur" not in html
    # Le support du test (observations complètes, apparié) est dit : ce n'est pas celui
    # d'un agrégat quand un moteur a perdu une unité.
    assert "(20 observations complètes)" in html


def test_incomplete_aggregate_shows_scored_over_expected() -> None:
    """A3 : un agrégat qui a perdu une unité en échec porte « n notés / n
    attendus » ; un agrégat complet ne porte rien."""
    result = _result()
    pero = result.pipelines[1].model_copy(
        update={
            "conditional_aggregate": (
                MetricScore(metric="cer", value=0.045, support=19, expected=20),
            )
        }
    )
    tess = result.pipelines[0].model_copy(
        update={
            "conditional_aggregate": (
                MetricScore(metric="cer", value=0.07, support=20, expected=20),
            )
        }
    )
    result = result.model_copy(update={"pipelines": (tess, pero)})
    html = KeyMeasuresSection().render(result, SectionContext())
    assert html is not None
    assert ">19/20</span>" in html
    assert "20/20" not in html
    en = KeyMeasuresSection().render(result, SectionContext(lang="en"))
    assert en is not None and "19 documents scored out of 20 expected" in en


def test_none_without_cer() -> None:
    manifest = RunManifest(
        run_id="r", corpus_name="c", n_documents=1, code_version="1.0",
        started_at=FIXED, completed_at=FIXED,
    )
    result = RunResult(
        manifest=manifest,
        pipelines=(PipelineResult(
            line_outcomes_status=None,
            pipeline="p", view="text",
            conditional_aggregate=(MetricScore(metric="wer", value=0.1, support=1),),
        ),),
    )
    assert KeyMeasuresSection().render(result, SectionContext()) is None


def _friedman_result(**update: object) -> RunResult:
    row = RankAnalysisRow(
        metric="cer", test="friedman", pipelines=("a", "b", "c"), p=0.0017,
        n_documents=10,
        mean_ranks=(
            PipelineMeanRank(pipeline="a", mean_rank=1.2),
            PipelineMeanRank(pipeline="b", mean_rank=2.0),
            PipelineMeanRank(pipeline="c", mean_rank=2.8),
        ),
        pairwise=(
            NemenyiPair(a="a", b="b", p=0.3),
            NemenyiPair(a="a", b="c", p=0.004),
            NemenyiPair(a="b", b="c", p=0.3),
        ),
    ).model_copy(update=update)
    return RunResult(
        manifest=RunManifest(
            run_id="r", corpus_name="c", n_documents=10, code_version="1.0",
            started_at=FIXED, completed_at=FIXED,
        ),
        pipelines=(_pipe("a", 0.05), _pipe("b", 0.06), _pipe("c", 0.07)),
        analyses=(
            Analysis(
                scope="corpus", view="text", payload=RankAnalysesPayload(rows=(row,))
            ),
        ),
    )


def test_three_engines_are_a_friedman() -> None:
    """D7 : à 3 pipelines l'analyse de rangs est un Friedman — jamais
    « Wilcoxon »."""
    html = KeyMeasuresSection().render(_friedman_result(), SectionContext())
    assert html is not None
    assert "Friedman : p = 0,0017" in html and "Wilcoxon" not in html
    assert "entre les 3 moteurs" in html
    assert not verdicts(html)
    en = KeyMeasuresSection().render(_friedman_result(), SectionContext(lang="en"))
    assert en is not None
    assert "Friedman: p = 0.0017" in en
    assert not verdicts(en)


def test_a_rank_analysis_not_computed_says_why() -> None:
    manifest = RunManifest(
        run_id="r", corpus_name="c", n_documents=3, code_version="1.0",
        started_at=FIXED, completed_at=FIXED,
    )
    row = RankAnalysisRow(
        metric="cer", test="wilcoxon", pipelines=("a", "b"), reason="no_difference",
        n_documents=3, n_nonzero=0,
    )
    result = RunResult(
        manifest=manifest,
        pipelines=(_pipe("a", 0.05), _pipe("b", 0.06)),
        analyses=(
            Analysis(
                scope="corpus", view="text", payload=RankAnalysesPayload(rows=(row,))
            ),
        ),
    )
    html = KeyMeasuresSection().render(result, SectionContext())
    assert html is not None
    assert (
        "test non calculé : aucune différence entre pipelines sur les 3 "
        "observations complètes." in html
    )
    # Sans payload : le dire, pas se taire.
    bare = KeyMeasuresSection().render(
        result.model_copy(update={"analyses": ()}), SectionContext(lang="en")
    )
    assert bare is not None and "test not computed." in bare


def _with_views(*views: object) -> RunResult:
    result = _result()
    manifest = result.manifest.model_copy(update={"view_specs": views})
    return result.model_copy(update={"manifest": manifest})


def test_the_convention_is_written_next_to_the_figure() -> None:
    """D-285 : un CER ne se lit pas sans sa normalisation. Nom du profil et
    définition, dérivée de ses leviers, sous le titre de la vue, FR et EN ;
    et ce qui rend le chiffre comparable aux outils de référence."""
    from cinoc.domain.artifacts import ArtifactType
    from cinoc.domain.evaluation import EvaluationView

    texts = frozenset({ArtifactType.RAW_TEXT})
    view = EvaluationView(name="text", candidate_types=texts)
    fr = KeyMeasuresSection().render(_with_views(view), SectionContext())
    en = KeyMeasuresSection().render(_with_views(view), SectionContext(lang="en"))
    assert fr is not None and en is not None
    assert "Normalisation <code>flat_text</code> : NFC, invisibles retirés" in fr
    assert "saut de ligne compris" in fr and "« texte (lignes) »" in fr
    assert "every whitespace run, line breaks included" in en
    assert "“text (lines)”" in en and "saut de ligne" not in en
    lines = view.model_copy(update={"normalization_profile": "keep_line_breaks"})
    html = KeyMeasuresSection().render(_with_views(lines), SectionContext())
    assert html is not None and "sauts de ligne comptés" in html
    raw = view.model_copy(update={"normalization_profile": None})
    html = KeyMeasuresSection().render(_with_views(raw), SectionContext())
    assert html is not None and "aucune normalisation (comparaison brute)" in html


def test_only_established_metrics_enter_the_headline() -> None:
    """D-289 : ``char_accuracy`` (adaptée, 1 − CER borné) n'est pas classée ;
    le classement ne porte que les établies (cer, wer ; mer masqué)."""
    html = KeyMeasuresSection().render(_result(), SectionContext())
    assert html is not None
    head = html.split("<tbody>")[0]
    assert "CER ↓" in head and "WER ↓" in head
    assert "Exact" not in head and "CHAR_ACCURACY" not in head
    assert "établies" in html and "au diagnostic" in html


def _with_usage(*, resumed: tuple[tuple[str, str], ...] = ()) -> RunResult:
    from cinoc.domain.usage import ResourceUsage
    from tests.unit_support import unit_usage

    base = _result()
    usage = (
        unit_usage(document_id="d1", pipeline="pero",
                      usage=ResourceUsage(duration_seconds=60.0)),
        unit_usage(document_id="d2", pipeline="pero",
                      usage=ResourceUsage(duration_seconds=67.0)),
        unit_usage(document_id="d1", pipeline="tesseract",
                      usage=ResourceUsage(duration_seconds=2.5)),
        # Une unité en échec n'a rien mesuré : elle ne fait pas une page rapide.
        unit_usage(document_id="d2", pipeline="tesseract",
                      usage=ResourceUsage(), outcome="failed", reason="engine"),
    )
    usage = tuple(
        u.model_copy(update={"resumed": (u.pipeline, u.document_id) in resumed})
        for u in usage
    )
    return base.model_copy(update={"usage": usage})


def test_duration_per_page_is_a_default_column() -> None:
    """Pilote D11 (D-281) : un VLM 25 fois plus lent ne se lisait qu'au mode
    détaillé. La durée par page est au tableau par défaut, triable."""
    html = KeyMeasuresSection().render(_with_usage(), SectionContext())
    assert html is not None
    assert "s/page ↓" in html and "durée par page" in html
    assert 'data-sort="63.500000">63,5<' in html  # (60 + 67) / 2
    assert 'data-sort="2.500000">2,5<' in html  # l'échec n'est pas compté
    assert "archive de reprise" not in html
    english = KeyMeasuresSection().render(
        _with_usage(), SectionContext(lang="en")
    )
    assert english is not None and ">63.5<" in english


def test_a_run_with_an_archive_but_nothing_resumed_has_no_inheritance_note() -> None:
    """Le ``RunResult`` dit maintenant quelles unités sont reprises (D10) : une
    archive sans reprise n'appelle plus de note générique."""
    html = KeyMeasuresSection().render(
        _with_usage(), SectionContext()
    )
    assert html is not None and "↺" not in html and "première exécution" not in html


def test_a_resumed_unit_s_duration_is_not_presented_as_measured() -> None:
    """D10 (pilote D-281) : une unité reprise garde la durée de sa première
    exécution. La cellule est marquée, et la note sépare, par pipeline, ce que
    ce run a mesuré de ce qu'il a relu."""
    html = KeyMeasuresSection().render(
        _with_usage(resumed=(("pero", "d1"),)),
        SectionContext(),
    )
    assert html is not None
    assert ">63,5 ↺<" in html  # la valeur reste, marquée
    assert ">2,5<" in html  # tesseract : rien de repris, rien de marqué
    assert "1 mesurée(s) par ce run (67,0 s/page)" in html
    assert "1 reprise(s) du cache (60,0 s/page" in html
    assert "première exécution" in html
    english = KeyMeasuresSection().render(
        _with_usage(resumed=(("pero", "d1"),)),
        SectionContext(lang="en"),
    )
    assert english is not None and "1 resumed from the cache" in english


def test_an_offline_rescore_measures_no_duration() -> None:
    """Re-notation ``--offline`` : tout est repris, rien n'est mesuré — le
    rapport le dit au lieu d'afficher des durées comme celles de ce run."""
    every = (("pero", "d1"), ("pero", "d2"), ("tesseract", "d1"), ("tesseract", "d2"))
    html = KeyMeasuresSection().render(
        _with_usage(resumed=every), SectionContext()
    )
    assert html is not None
    assert "aucune durée n'est mesurée par ce run" in html
    assert ">63,5 ↺<" in html and ">2,5 ↺<" in html


def test_no_duration_column_without_measured_durations() -> None:
    html = KeyMeasuresSection().render(_result(), SectionContext())
    assert html is not None and "s/page" not in html and "durée" not in html


def test_each_test_names_the_view_it_judges() -> None:
    """S34b, n° 14 : une différence dans « texte (lignes) », un CER à 0 dans
    « texte » — deux analyses, deux vues, et rien ne le disait. Plusieurs vues :
    chaque analyse nomme la sienne, et le chapeau dit qu'une inférence ne vaut que
    pour sa vue."""
    base = _result(rank=_wilcoxon(0.03))
    lignes = tuple(
        p.model_copy(update={"view": "texte (lignes)"}) for p in base.pipelines
    )
    deux = base.model_copy(update={"pipelines": base.pipelines + lignes})
    fr = KeyMeasuresSection().render(deux, SectionContext())
    en = KeyMeasuresSection().render(deux, SectionContext(lang="en"))
    assert fr is not None and en is not None
    assert "Analyse de rangs inter-moteurs (CER, vue « Texte (lignes) »)" in fr
    assert "ne vaut que pour sa vue" in fr
    assert "Inter-engine rank analysis (CER, view “Text (lines)”)" in en
    seule = KeyMeasuresSection().render(base, SectionContext())
    assert seule is not None and "Analyse de rangs inter-moteurs (CER)" in seule
