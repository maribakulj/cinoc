"""Section cross_engine : inférence appariée (familles déclarées, lignes
exploratoires, motifs), analyses de rangs, ``None`` si rien à lire.

Étendue 4e.1 : blocs ``inter_engine`` (complémentarité oracle + divergence JS),
avec la borne bag-of-words **documentée dans la prose** (anti-surinterprétation).
Tranche I : la section lit les payloads ``paired_inference`` et ``rank_analyses``
(``CONTRATS.md`` § 2.1 d) — jamais de verdict, un statut par ligne.
"""

from __future__ import annotations

from datetime import UTC, datetime

from cinoc.domain.evaluation import Hypothesis
from cinoc.domain.run import RunManifest
from cinoc.evaluation.analysis import (
    Analysis,
    ComplementarityDocument,
    EngineTokenRecall,
    InterEngineComplementarity,
    InterEngineDivergence,
    InterEnginePayload,
    PairedInferencePayload,
    RankAnalysesPayload,
    TaxonomyDivergencePair,
)
from cinoc.evaluation.inference_payloads import (
    InferenceFamily,
    NemenyiPair,
    PairedInferenceRow,
    PipelineMeanRank,
    RankAnalysisRow,
)
from cinoc.evaluation.result import RunResult
from cinoc.reports.section import SectionContext
from cinoc.reports.sections.cross_engine import CrossEngineSection
from tests.adversarial._contrat import etiquette_exploratoire, verdicts

FIXED = datetime(2026, 1, 1, tzinfo=UTC)


def _manifest() -> RunManifest:
    return RunManifest(
        run_id="r",
        corpus_name="c",
        n_documents=2,
        code_version="1.0",
        started_at=FIXED,
        completed_at=FIXED,
    )


def _row(**update: object) -> PairedInferenceRow:
    base: dict[str, object] = {
        "metric": "cer",
        "estimand": "micro",
        "pair": ("alpha", "beta"),
        "delta": -0.0123,
        "status": "confirmatory",
        "p": 0.0234,
        "p_holm": 0.0468,
        "ci_low": -0.02,
        "ci_high": None,
        "unit": "document",
        "n_units": 10,
        "n_nonzero": 10,
        "n_eff_ref": 7.5,
        "family": "primary",
    }
    return PairedInferenceRow(**(base | update))  # type: ignore[arg-type]


def _paired(*rows: PairedInferenceRow, families: bool = True) -> RunResult:
    members = (
        Hypothesis(view="text", metric="cer", estimand="micro", pair=("alpha", "beta")),
        Hypothesis(view="text", metric="cer", estimand="macro", pair=("alpha", "beta")),
    )
    return RunResult(
        manifest=_manifest(),
        analyses=(
            Analysis(
                scope="corpus",
                view="text",
                payload=PairedInferencePayload(
                    alpha=0.05,
                    rows=rows,
                    families=(
                        (
                            InferenceFamily(
                                role="primary", m=2, n0_required=7, members=members
                            ),
                        )
                        if families
                        else ()
                    ),
                ),
            ),
        ),
    )


def _friedman() -> RankAnalysisRow:
    return RankAnalysisRow(
        metric="cer",
        test="friedman",
        pipelines=("alpha", "beta", "gamma"),
        p=0.0017,
        n_documents=10,
        mean_ranks=(
            PipelineMeanRank(pipeline="alpha", mean_rank=1.2),
            PipelineMeanRank(pipeline="beta", mean_rank=2.0),
            PipelineMeanRank(pipeline="gamma", mean_rank=2.8),
        ),
        pairwise=(
            NemenyiPair(a="alpha", b="beta", p=0.31),
            NemenyiPair(a="alpha", b="gamma", p=0.0042),
            NemenyiPair(a="beta", b="gamma", p=0.29),
        ),
    )


def _ranks(*rows: RankAnalysisRow) -> RunResult:
    return RunResult(
        manifest=_manifest(),
        analyses=(
            Analysis(
                scope="corpus", view="text", payload=RankAnalysesPayload(rows=rows)
            ),
        ),
    )


def test_declared_row_shows_delta_p_holm_interval_and_status() -> None:
    html = CrossEngineSection().render(_paired(_row()), SectionContext())
    assert html is not None
    assert "Inférence appariée et analyses de rangs" in html
    # Δ = A − B, p, p corrigée de Holm, IC (côté haut non borné), unités.
    assert "-0,0123" in html
    assert "0,0234" in html and "0,0468" in html
    assert "[-0,0200 ; +∞]" in html
    assert "10 documents (10)" in html
    assert "confirmatoire (famille principale)" in html
    # La famille : m, n₀ requis, et ce qu'elle laisse rejetable.
    assert "m = 2" in html and "n₀ requis = 7" in html
    assert "un rejet y est possible" in html
    assert not verdicts(html)


def test_a_family_without_enough_units_says_no_rejection_is_possible() -> None:
    html = CrossEngineSection().render(
        _paired(_row(n_units=5, n_nonzero=5, p=0.0625, p_holm=0.125)),
        SectionContext(),
    )
    assert html is not None
    assert "aucun rejet possible" in html


def test_no_declaration_says_so_and_exploratory_rows_are_folded() -> None:
    row = _row(status="exploratory", p_holm=None, family=None)
    html = CrossEngineSection().render(_paired(row, families=False), SectionContext())
    assert html is not None
    assert "Aucune hypothèse déclarée" in html
    assert "<details>" in html and "exploratoire (hors famille)" in html
    assert etiquette_exploratoire(html)
    assert "0,0468" not in html  # aucune p corrigée sans famille déclarée


def test_a_not_estimable_row_keeps_its_point_delta_and_gives_its_reason() -> None:
    row = _row(
        metric="mer",
        status="not_estimable",
        reason="hypothesis_denominator",
        p=None,
        p_holm=None,
        ci_low=None,
        ci_high=None,
        n_nonzero=None,
    )
    for lang, text in (("fr", "non estimable"), ("en", "not estimable")):
        html = CrossEngineSection().render(_paired(row), SectionContext(lang=lang))
        assert html is not None and text in html
        assert "-0,0123" in html or "-0.0123" in html
        assert "IC 95" not in html.replace("IC 95 % (inversion)", "")
        assert not verdicts(html)


def test_rank_analyses_render_friedman_with_its_nemenyi_pairs() -> None:
    html = CrossEngineSection().render(_ranks(_friedman()), SectionContext())
    assert html is not None
    assert "Friedman" in html and "0,0017" in html
    assert "alpha − gamma : 0,0042" in html  # Nemenyi par permutation
    assert "permutation" in html and "χ²" in html  # jamais le χ², et on le dit
    assert not verdicts(html)


def test_rank_row_not_computed_gives_its_reason() -> None:
    row = RankAnalysisRow(
        metric="cer",
        test="wilcoxon",
        pipelines=("alpha", "beta"),
        reason="no_difference",
        n_documents=6,
        n_nonzero=0,
    )
    html = CrossEngineSection().render(_ranks(row), SectionContext())
    assert html is not None
    assert "aucune différence entre pipelines" in html


def test_empty_result_returns_none() -> None:
    empty = RunResult(manifest=_manifest())
    assert CrossEngineSection().render(empty, SectionContext()) is None


def _inter_engine_result() -> RunResult:
    """Témoin : payload ``inter_engine`` seul (aucun scalaire cross_engine)."""
    payload = InterEnginePayload(
        complementarity=InterEngineComplementarity(
            n_documents=3,
            n_reference_tokens=120,
            oracle_recall=0.95,
            best_single_recall=0.9,
            best_engine="alpha",
            absolute_gap=0.05,
            relative_gap=0.5,
            per_engine_recall=(
                EngineTokenRecall(pipeline="alpha", recall=0.9),
                EngineTokenRecall(pipeline="beta", recall=0.85),
            ),
            per_document=(
                ComplementarityDocument(
                    document_id="d2",
                    oracle_recall=0.9,
                    best_single_recall=0.7,
                    absolute_gap=0.2,
                ),
            ),
        ),
        taxonomy_divergence=InterEngineDivergence(
            pairs=(
                TaxonomyDivergencePair(a="alpha", b="beta", divergence=0.1887),
            ),
            max_pair=TaxonomyDivergencePair(a="alpha", b="beta", divergence=0.1887),
        ),
    )
    return RunResult(
        manifest=_manifest(),
        analyses=(Analysis(scope="corpus", view="text", payload=payload),),
    )


def test_inter_engine_blocks_render_with_documented_bound() -> None:
    # Le payload seul suffit (pas de scalaire cross_engine requis) ; la borne
    # bag-of-words est documentée dans la prose (anti-surinterprétation).
    html = CrossEngineSection().render(_inter_engine_result(), SectionContext())
    assert html is not None
    assert "complémentarité" in html
    assert "oracle" in html
    assert "Borne supérieure" in html and "ordre est ignoré" in html
    assert "95,0%" in html and "90,0%" in html  # oracle + meilleur seul
    assert "alpha" in html and "beta" in html
    assert "d2" in html and "20,0%" in html  # document au plus fort écart
    assert "Jensen-Shannon" in html
    assert "0,1887" in html  # divergence de la paire (et de max_pair)
    # Déterminisme bit-à-bit du rendu.
    assert html == CrossEngineSection().render(_inter_engine_result(), SectionContext())


def test_renders_english_labels() -> None:
    result = _paired(_row())
    html = CrossEngineSection().render(result, SectionContext(lang="en"))
    assert html is not None
    assert "Paired inference and rank analyses" in html
    assert "Inférence appariée" not in html
    assert "confirmatory (primary family)" in html and "95% CI (inversion)" in html
    assert "required n₀ = 7" in html
    assert not verdicts(html) and "significatif" not in html
    ranks = CrossEngineSection().render(_ranks(_friedman()), SectionContext(lang="en"))
    assert ranks is not None
    assert "alpha − gamma : 0.0042" in ranks and "never the χ² approximation" in ranks
    assert ">View<" not in html and "Vue" not in html
    # Le bloc inter-moteurs (complémentarité + divergence) bascule aussi en EN.
    inter = CrossEngineSection().render(
        _inter_engine_result(), SectionContext(lang="en")
    )
    assert inter is not None
    assert "engine complementarity" in inter and "complémentarité" not in inter
    assert "Upper bound" in inter and "Borne supérieure" not in inter


def test_divergence_without_max_pair_says_identical_profiles() -> None:
    payload = InterEnginePayload(
        taxonomy_divergence=InterEngineDivergence(
            pairs=(TaxonomyDivergencePair(a="alpha", b="beta", divergence=0.0),),
            max_pair=None,
        ),
    )
    result = RunResult(
        manifest=_manifest(),
        analyses=(Analysis(scope="corpus", view="text", payload=payload),),
    )
    html = CrossEngineSection().render(result, SectionContext())
    assert html is not None
    assert "identiques" in html  # pas de « paire la plus divergente » inventée
    assert "0,0000" in html


def _with_documents(result: RunResult, *clusters: str | None) -> RunResult:
    from cinoc.evaluation.result import RunDocumentResult

    documents = tuple(
        RunDocumentResult(
            document_id=f"d{i}", pipeline="alpha", view="text", cluster=cluster
        )
        for i, cluster in enumerate(clusters)
    )
    return result.model_copy(update={"documents": documents})


def test_without_declared_cluster_documents_are_said_independent() -> None:
    """Cinoc ne crée aucune grappe ; sans déclaration, il dit ce que ses tests
    supposent — des documents indépendants — et que les scores par document
    n'en dépendent pas (D-315)."""
    ctx = SectionContext(lang="fr")
    html = str(
        CrossEngineSection().render(_with_documents(_paired(_row()), None, None), ctx)
    )
    assert "supposé indépendant des" in html
    assert "<code>cluster</code>" in html
    en = str(
        CrossEngineSection().render(
            _with_documents(_paired(_row()), None, None), SectionContext(lang="en")
        )
    )
    assert "assumed independent of the" in en


def test_with_declared_clusters_the_independence_note_is_absent() -> None:
    html = str(
        CrossEngineSection().render(
            _with_documents(_paired(_row()), "journal-a", "journal-b"),
            SectionContext(lang="fr"),
        )
    )
    assert "supposé indépendant" not in html
