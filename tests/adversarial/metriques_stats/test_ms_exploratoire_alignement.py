"""Tranche 1b — verdicts exploratoires et chemins d'alignement (révision n° 7).

**Verdicts de l'ancienne inférence** (§ 2.1 d). Jusqu'à la tranche I, aucun
verdict n'est confirmatoire : tout résultat de test produit par l'ancienne
inférence est étiqueté **exploratoire** dans le rapport et dans le ``RunResult``,
et le mot « significatif » n'est plus employé comme verdict. Les p brutes et
corrigées restent publiées **comme nombres**. Périmètre (inventaire du 28/11) :
tests inter-moteurs (sections ``cross_engine`` et ``key_measures``,
``_inference_text``) ; scalaire ``significance_p`` ; tendances de l'historique
web (couvertes par ``tests/interfaces/web/test_history_trends.py``).

**Chemins d'alignement** (§ 2.1 a, § 6.2). Les confusions et la taxonomie
gardent *temporairement* le chemin RapidFuzz ; la convention est inscrite dans
chaque résultat (``alignment_path: "rapidfuzz"``, contre ``"canonical"`` pour les
comptes), et le résultat ne prétend pas décomposer les comptes canoniques quand
leur ventilation S/D/I diverge (« ab » → « ba » : canonique (2, 0, 0),
RapidFuzz (0, 1, 1)).

Formes d'API fixées dans ``tests/adversarial/_contrat.py`` : ``status``,
``alignment_path``, ``matches_canonical_counts``.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cinoc.domain.run import RunManifest
from cinoc.evaluation.analysis import (
    Analysis,
    DiagnosticsPayload,
    PairedInferencePayload,
    RankAnalysesPayload,
    TaxonomyPayload,
)
from cinoc.evaluation.inference_payloads import (
    NemenyiPair,
    PairedInferenceRow,
    PipelineMeanRank,
    RankAnalysisRow,
)
from cinoc.evaluation.result import MetricScore, PipelineResult, RunResult
from cinoc.reports.section import SectionContext
from cinoc.reports.sections import _inference_text as inference_text
from cinoc.reports.sections.cross_engine import CrossEngineSection
from cinoc.reports.sections.key_measures import KeyMeasuresSection
from tests.adversarial._contrat import (
    chemin_alignement,
    concordance_canonique,
    etiquette_exploratoire,
    statistique,
    verdicts,
)
from tests.adversarial.metriques_stats.ms_support import (
    Bench,
    letters,
    observation,
    substitute,
    view,
)
from tests.adversarial.metriques_stats.ms_support import aggregate as bench_aggregate

pytestmark = [pytest.mark.tranche("1b"), pytest.mark.valide]

FIXED = datetime(2026, 1, 1, tzinfo=UTC)

# --------------------------------------------------------------------------
# Tranche I : plus de verdict ; chaque ligne porte son statut (RunResult).
# --------------------------------------------------------------------------
#
# Révision n° 7 : « tout résultat de test de l'ancienne inférence est étiqueté
# exploratoire ». La tranche I remplace le payload ``inference`` par
# ``paired_inference`` (statut par ligne : confirmatoire, exploratoire, non
# estimable) et ``rank_analyses`` ; ce qui demeure est l'interdit de tout libellé
# de verdict, et la p publiée comme nombre.


def _inference_bench(tmp_path: Path, errors: dict[str, list[int]]) -> Bench:
    """Huit documents de 100 caractères ; ``errors[nom][i]`` substitutions."""
    bench = Bench(tmp_path)
    for i in range(8):
        reference = letters(100, seed=i + 1)
        bench.document(f"d{i + 1}", reference)
        for name, counts in errors.items():
            bench.output(name, f"d{i + 1}", substitute(reference, counts[i]))
    return bench


A = [1, 2, 1, 3, 2, 1, 2, 3]
B = [0, 1, 0, 2, 1, 0, 1, 2]  # B fait une erreur de moins que A, partout
C = [2, 3, 2, 4, 3, 2, 3, 4]


def _lignes_exploratoires(result: RunResult) -> list[dict[str, object]]:
    brut = json.loads(result.model_dump_json())
    return [
        row
        for a in brut["analyses"]
        if a["payload"]["kind"] == "paired_inference"
        for row in a["payload"]["rows"]
    ]


@pytest.mark.parametrize(
    ("errors", "test"),
    [
        pytest.param({"A": A, "B": B}, "wilcoxon", id="wilcoxon"),
        pytest.param({"A": A, "B": B, "C": C}, "friedman", id="friedman"),
    ],
)
def test_exploratoire__les_lignes_hors_famille_portent_leur_statut(
    tmp_path: Path, errors: dict[str, list[int]], test: str
) -> None:
    """Rév. 7 puis tranche I, § 2.1 d : sans famille déclarée, toute ligne
    d'inférence demandée est ``exploratory`` dans le ``RunResult`` (jamais
    ``confirmatory``, aucune p corrigée) ; l'analyse de rangs garde sa p comme
    **nombre** (ici A et B diffèrent du même signe sur les 8 documents : Wilcoxon
    exact p = 2/2⁸ = 0,0078125) ; le statut survit à l'aller-retour JSON."""
    result = _inference_bench(tmp_path, errors).run(view(["cer"]), analyses="toutes")
    lignes = _lignes_exploratoires(result)
    assert lignes and {ligne["status"] for ligne in lignes} == {"exploratory"}
    assert all(ligne["p_holm"] is None for ligne in lignes)
    rangs = [
        r
        for a in result.analyses
        if a.payload.kind == "rank_analyses"
        for r in a.payload.rows
        if r.test == test
    ]
    assert rangs and rangs[0].p is not None
    if test == "wilcoxon":
        assert rangs[0].p == pytest.approx(2 / 2**8)
    reloaded = RunResult.model_validate_json(result.model_dump_json())
    assert _lignes_exploratoires(reloaded) == lignes


# --------------------------------------------------------------------------
# Aucun libellé de verdict dans les sections et dans le texte d'inférence.
# --------------------------------------------------------------------------


def _row(status: str, **update: object) -> PairedInferenceRow:
    base: dict[str, object] = {
        "metric": "cer", "estimand": "micro", "pair": ("alpha", "beta"),
        "delta": -0.01, "status": status, "p": 0.03, "p_holm": None,
        "ci_low": -0.02, "ci_high": 0.0, "unit": "document", "n_units": 10,
        "n_informative": 10, "n_eff_ref": 9.0, "family": None,
    }
    if status == "confirmatory":
        base |= {"p_holm": 0.06, "family": "primary"}
    if status == "not_estimable":
        base |= {
            "reason": "hypothesis_denominator", "p": None, "ci_low": None,
            "ci_high": None,
        }
    return PairedInferenceRow(**(base | update))  # type: ignore[arg-type]


def _wilcoxon(p: float | None) -> RankAnalysisRow:
    return RankAnalysisRow(
        metric="cer", test="wilcoxon", pipelines=("alpha", "beta"), p=p,
        reason=None if p is not None else "no_difference", n_documents=10,
        n_nonzero=10 if p is not None else 0,
        mean_ranks=(
            PipelineMeanRank(pipeline="alpha", mean_rank=1.2),
            PipelineMeanRank(pipeline="beta", mean_rank=1.8),
        ),
    )


def _friedman(p: float | None) -> RankAnalysisRow:
    return RankAnalysisRow(
        metric="cer", test="friedman", pipelines=("alpha", "beta", "gamma"), p=p,
        reason=None if p is not None else "no_difference", n_documents=10,
        mean_ranks=(
            PipelineMeanRank(pipeline="alpha", mean_rank=1.2),
            PipelineMeanRank(pipeline="beta", mean_rank=2.0),
            PipelineMeanRank(pipeline="gamma", mean_rank=2.8),
        ),
        pairwise=(
            NemenyiPair(a="alpha", b="beta", p=0.31),
            NemenyiPair(a="alpha", b="gamma", p=0.004),
            NemenyiPair(a="beta", b="gamma", p=0.29),
        ),
    )


#: nom → (lignes appariées, ligne de rangs, p brute de rangs). Chaque cas couvre un
#: statut (confirmatoire, exploratoire, non estimable) ou un test de rangs.
CASES: dict[str, tuple[tuple[PairedInferenceRow, ...], RankAnalysisRow, float]] = {
    "confirmatoire": ((_row("confirmatory"),), _wilcoxon(0.03), 0.03),
    "exploratoire": ((_row("exploratory"),), _wilcoxon(0.03), 0.03),
    "non_estimable": ((_row("not_estimable"),), _wilcoxon(0.03), 0.03),
    "friedman_avec_paires": ((_row("exploratory"),), _friedman(0.0017), 0.0017),
}


def _pipe(name: str, cer: float) -> PipelineResult:
    return PipelineResult(
        line_outcomes_status=None,
        pipeline=name,
        view="text",
        conditional_aggregate=(
            MetricScore(metric="cer", value=cer, support=900),
            MetricScore(metric="wer", value=round(cer * 2, 4), support=160),
        ),
    )


def _run_result(
    rows: tuple[PairedInferenceRow, ...], rank: RankAnalysisRow
) -> RunResult:
    """Un run dont l'inférence est ``rows`` et ``rank`` : les sections la lisent."""
    names = list(rank.pipelines)
    cross = (
        MetricScore(metric="text:cer:significance_p", value=rank.p, support=10),
    )
    return RunResult(
        manifest=RunManifest(
            run_id="r",
            corpus_name="c",
            n_documents=10,
            code_version="1.0",
            started_at=FIXED,
            completed_at=FIXED,
        ),
        pipelines=tuple(_pipe(n, 0.05 + 0.01 * i) for i, n in enumerate(names)),
        cross_engine=cross,
        analyses=(
            Analysis(
                scope="corpus",
                view="text",
                payload=PairedInferencePayload(alpha=0.05, rows=rows),
            ),
            Analysis(
                scope="corpus", view="text", payload=RankAnalysesPayload(rows=(rank,))
            ),
        ),
    )


def _decimal(value: float, lang: str) -> str:
    text = f"{value:.4f}"
    return text.replace(".", ",") if lang == "fr" else text


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("case", list(CASES))
@pytest.mark.parametrize("section", [CrossEngineSection, KeyMeasuresSection])
def test_exploratoire__aucun_libelle_de_verdict_dans_les_sections(
    section: type, case: str, lang: str
) -> None:
    """Rév. 7 puis tranche I, § 2.1 d : ni « significatif / significative(s) » (FR),
    ni « significant » (EN) — ni « non sig. » — n'est employé comme verdict dans
    ``cross_engine`` et ``key_measures``, quel que soit le statut de la ligne
    (confirmatoire, exploratoire, non estimable) ou le test de rangs ; les p
    (brute, corrigée de Holm d'une ligne confirmatoire) y restent écrites comme
    nombres, et l'analyse de rangs porte l'étiquette « exploratoire » (FR) /
    « exploratory » (EN) dans les mesures clés."""
    rows, rank, p = CASES[case]
    html = section().render(_run_result(rows, rank), SectionContext(lang=lang))
    assert html is not None
    employes = verdicts(html)
    assert not employes, f"libellé de verdict employé : {employes}"
    assert _decimal(p, lang) in html
    if section is KeyMeasuresSection:
        assert etiquette_exploratoire(html, lang)
    if case == "confirmatoire" and section is CrossEngineSection:
        assert _decimal(0.06, lang) in html  # p corrigée de Holm, publiée comme nombre


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_exploratoire__le_texte_dinference_n_emploie_aucun_verdict(lang: str) -> None:
    """Rév. 7 : le texte partagé (``_inference_text``) — statut d'une ligne, motif
    de non-estimabilité, motif d'absence d'une analyse de rangs, phrase de famille —
    n'emploie aucun libellé de verdict, FR et EN. Le Nemenyi nomme la paire
    (alpha − gamma) avec sa p, sans la dire « significative »."""
    textes = [
        inference_text.status_label(_row(s), lang)
        for s in ("confirmatory", "exploratory", "not_estimable")
    ]
    textes += [
        inference_text.reason_text(reason, lang)
        for reason in (
            "hypothesis_denominator", "no_macro", "empty_support",
            "zero_reference", "not_in_view",
        )
    ]
    textes += [
        inference_text.rank_reason_text(reason, lang)
        for reason in ("no_difference", "empty_support")
    ]
    for texte in textes:
        assert texte and not verdicts(texte), texte
    html = CrossEngineSection().render(
        _run_result((_row("exploratory"),), _friedman(0.0017)),
        SectionContext(lang=lang),
    )
    assert html is not None and "alpha − gamma" in html and not verdicts(html)


# --------------------------------------------------------------------------
# Chemins d'alignement : ``alignment_path`` et concordance avec les comptes.
# --------------------------------------------------------------------------


def _payload(result: RunResult, kind: type) -> object:
    (found,) = [a.payload for a in result.analyses if isinstance(a.payload, kind)]
    return found


def _single(tmp_path: Path, reference: str, hypothesis: str) -> RunResult:
    bench = Bench(tmp_path)
    bench.document("d", reference)
    bench.output("p", "d", hypothesis)
    return bench.run(view(["cer", "wer"]))


def test_alignement__confusions_et_taxonomie_portent_leur_chemin(
    tmp_path: Path,
) -> None:
    """Rév. 7 : les analyses qualitatives qui nomment des éditions gardent le
    chemin RapidFuzz *et le disent* : ``alignment_path == "rapidfuzz"`` dans les
    résultats « confusions » (``diagnostics``) et « taxonomie »."""
    result = _single(tmp_path, "abc def", "abd dex")
    assert chemin_alignement(_payload(result, DiagnosticsPayload)) == "rapidfuzz"
    assert chemin_alignement(_payload(result, TaxonomyPayload)) == "rapidfuzz"


def test_alignement__les_comptes_portent_la_convention_canonique(
    tmp_path: Path,
) -> None:
    """Rév. 7 : les comptes S/D/I (statistique d'édition du CER et du WER, et leur
    agrégat) portent la convention ``alignment_path == "canonical"``."""
    result = _single(tmp_path, "abc def", "abd dex")
    for metric in ("cer", "wer"):
        assert chemin_alignement(
            statistique(observation(result, "p", "d", metric))
        ) == ("canonical")
        assert chemin_alignement(statistique(bench_aggregate(result, "p", metric))) == (
            "canonical"
        )


def test_alignement__confusions_sans_concordance_quand_les_comptes_divergent(
    tmp_path: Path,
) -> None:
    """Rév. 7, contre-exemple « ab » → « ba » : les comptes canoniques sont
    (S, D, I) = (2, 0, 0) (distance 2, S maximal) ; l'alignement RapidFuzz est
    (0, 1, 1) et ne nomme **aucune** substitution. L'analyse « confusions » ne
    prétend donc pas décomposer les S du CER : l'indicateur de concordance vaut
    faux."""
    result = _single(tmp_path, "ab", "ba")
    cer = statistique(observation(result, "p", "d", "cer"))
    assert (cer.substitutions, cer.deletions, cer.insertions) == (2, 0, 0)
    diagnostics = _payload(result, DiagnosticsPayload)
    assert concordance_canonique(diagnostics) is False


def test_alignement__taxonomie_sans_concordance_quand_les_comptes_divergent(
    tmp_path: Path,
) -> None:
    """Rév. 7, même contre-exemple sur les mots : « a b » → « b a ». Le WER
    canonique est (2, 0, 0) ; l'alignement RapidFuzz sépare une suppression et
    une insertion (« lacuna » 1, « insertion » 1). La taxonomie, qui range les D
    et I du WER en « lacuna » et « insertion », ne les décompose donc pas : sa
    concordance vaut faux."""
    result = _single(tmp_path, "a b", "b a")
    wer = statistique(observation(result, "p", "d", "wer"))
    assert (wer.substitutions, wer.deletions, wer.insertions) == (2, 0, 0)
    assert concordance_canonique(_payload(result, TaxonomyPayload)) is False


def test_alignement__concordance_vraie_quand_la_ventilation_est_la_meme(
    tmp_path: Path,
) -> None:
    """Rév. 7 (lecture directe de « concordance ») : sans ex æquo d'alignement
    — « abc » → « abd », « abc def » → « abc dex », une substitution —, la
    ventilation de l'analyse est celle des comptes canoniques, et l'indicateur
    vaut vrai (il n'est pas faux par défaut)."""
    result = _single(tmp_path, "abc def", "abc dex")
    assert concordance_canonique(_payload(result, DiagnosticsPayload)) is True
    assert concordance_canonique(_payload(result, TaxonomyPayload)) is True
