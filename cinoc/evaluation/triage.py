"""Le tri des pages du contrôle de segmentation (QC segmentation Q8, D-327) —
couche 3.

**Coût d'une page.** À reconnaisseur constant, ``taux(kept) − taux(ideal)`` sur les
mêmes caractères de la vérité terrain : ce que la segmentation gardée (GG) coûte
par rapport à une segmentation idéale (VV) — en fraction, 0,02 = 2 points de CER.
Les éditions viennent des statistiques suffisantes des notes **complètes** (K1) ;
une page dont l'un des deux pipelines n'a pas de note complète, ou sans caractère
de référence, est ``unmeasured`` : jamais une valeur inventée.

**Étiquette.** La règle est **déclarée** (:class:`~cinoc.domain.evaluation.TriageRule`,
aucun seuil par défaut). Le coût est entouré d'un intervalle au niveau déclaré par
l'approximation normale de deux taux sur ``n`` caractères,
``z · √((p_k(1 − p_k) + p_v(1 − p_v)) / n)`` (taux plafonnés à 1 pour la variance).
Elle traite les caractères comme indépendants : elle est **optimiste** (les erreurs
d'une ligne se suivent), et le dit ici plutôt que de l'enfouir. ``keep`` quand la
borne haute ne dépasse pas le seuil ; ``resegment`` quand la borne basse le dépasse ;
``undetermined`` sinon. L'égalité au seuil est ``keep`` (la borne ne le *dépasse*
pas).

**Strates.** Par strate : les effectifs de chaque étiquette, le coût médian des
pages mesurées, et le coût **micro** (Σ éditions / Σ caractères) avec son intervalle
par **grappe** (:func:`~cinoc.evaluation.sign_flip.sign_flip`, unités = grappes,
D-315) — les pages d'un même volume ne sont pas indépendantes.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from statistics import NormalDist, median

from cinoc.domain.evaluation import TriageRule
from cinoc.evaluation.aggregation import cluster_key, complete_statistic
from cinoc.evaluation.analysis import Analysis
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.qc_payloads import (
    PageTriage,
    SegmentationTriagePayload,
    StratumTriage,
    TriageLabel,
)
from cinoc.evaluation.result import RunDocumentResult
from cinoc.evaluation.sign_flip import sign_flip
from cinoc.evaluation.statistics import EditCounts, ErrorCounts

#: Graine des tirages de l'intervalle par grappe (au-delà de 16 grappes) : fixe,
#: le tri est déterministe.
_SEED = 0


@dataclass(frozen=True)
class _Page:
    triage: PageTriage
    #: Éditions de ``kept`` moins celles de ``ideal``, et les caractères ; ``None``
    #: pour une page non mesurée.
    delta: int | None
    reference_length: int


@dataclass(frozen=True)
class _Edits:
    edits: int
    reference_length: int


def _edits(
    documents: Sequence[RunDocumentResult], rule: TriageRule
) -> dict[tuple[str, str], _Edits]:
    out: dict[tuple[str, str], _Edits] = {}
    for document in documents:
        if document.view != rule.view:
            continue
        for score in document.scores:
            if score.metric != rule.metric:
                continue
            stat = complete_statistic(score)
            if stat is None:
                continue
            if isinstance(stat, EditCounts):
                edits = stat.edits
            elif isinstance(stat, ErrorCounts):
                edits = stat.errors
            else:
                raise EvaluationError(
                    f"règle de tri : {rule.metric!r} n'a pas de statistique "
                    "d'éditions — une métrique de type CER est attendue."
                )
            out[(document.pipeline, document.document_id)] = _Edits(
                edits, stat.reference_length
            )
    return out


def _label(low: float, high: float, threshold: float) -> TriageLabel:
    if high <= threshold:
        return "keep"
    if low > threshold:
        return "resegment"
    return "undetermined"


def _page(
    document: RunDocumentResult,
    edits: dict[tuple[str, str], _Edits],
    rule: TriageRule,
    z: float,
) -> _Page:
    kept = edits.get((rule.kept, document.document_id))
    ideal = edits.get((rule.ideal, document.document_id))
    identity = {
        "document_id": document.document_id,
        "stratum": document.stratum,
        "cluster": document.cluster,
    }
    n = kept.reference_length if kept is not None else 0
    if kept is None or ideal is None or n == 0 or ideal.reference_length != n:
        return _Page(PageTriage(**identity, label="unmeasured"), None, 0)
    rate_k, rate_v = kept.edits / n, ideal.edits / n
    cost = rate_k - rate_v
    p_k, p_v = min(rate_k, 1.0), min(rate_v, 1.0)
    half = z * math.sqrt((p_k * (1 - p_k) + p_v * (1 - p_v)) / n)
    resegmented = (
        edits.get((rule.resegmented, document.document_id))
        if rule.resegmented
        else None
    )
    rate_r = (
        resegmented.edits / n
        if resegmented is not None and resegmented.reference_length == n
        else None
    )
    return _Page(
        PageTriage(
            **identity,
            label=_label(cost - half, cost + half, rule.threshold),
            reference_length=n,
            rate_kept=rate_k,
            rate_ideal=rate_v,
            rate_resegmented=rate_r,
            cost=cost,
            low=cost - half,
            high=cost + half,
            gain=None if rate_r is None else rate_k - rate_r,
        ),
        kept.edits - ideal.edits,
        n,
    )


def _stratum(stratum: str | None, pages: list[_Page], alpha: float) -> StratumTriage:
    counts = {label: 0 for label in ("keep", "resegment", "undetermined", "unmeasured")}
    for page in pages:
        counts[page.triage.label] += 1
    measured = [p for p in pages if p.delta is not None]
    by_cluster: dict[tuple[str, str], tuple[int, int]] = {}
    for page in measured:
        key = cluster_key(page.triage.cluster, page.triage.document_id)
        e, n = by_cluster.get(key, (0, 0))
        by_cluster[key] = (e + (page.delta or 0), n + page.reference_length)
    units = [by_cluster[k] for k in sorted(by_cluster)]
    total_n = sum(n for _, n in units)
    cost = ci_low = ci_high = None
    n_draws = None
    if total_n > 0:
        cost = sum(e for e, _ in units) / total_n
        flip = sign_flip(
            [Fraction(e) for e, _ in units],
            [Fraction(n) for _, n in units],
            seed=_SEED,
            alpha=alpha,
        )
        ci_low, ci_high, n_draws = flip.ci_low, flip.ci_high, flip.n_draws
    costs = [p.triage.cost for p in measured if p.triage.cost is not None]
    return StratumTriage(
        stratum=stratum,
        **counts,
        clusters=len(units),
        median_cost=median(costs) if costs else None,
        cost=cost,
        ci_low=ci_low,
        ci_high=ci_high,
        n_draws=n_draws,
    )


def triage_analysis(
    rule: TriageRule, documents: Sequence[RunDocumentResult]
) -> Analysis:
    """Le tri des pages de ``documents`` selon ``rule`` (voir le module). Les pages
    sont celles que note le pipeline ``kept`` dans la vue de la règle."""
    pipelines = {d.pipeline for d in documents if d.view == rule.view}
    named = [rule.kept, rule.ideal, *([rule.resegmented] if rule.resegmented else [])]
    if missing := [p for p in named if p not in pipelines]:
        raise EvaluationError(
            f"règle de tri : pipeline(s) {missing} absent(s) de la vue "
            f"{rule.view!r} (pipelines notés : {sorted(pipelines)})."
        )
    z = NormalDist().inv_cdf((1 + rule.confidence) / 2)
    edits = _edits(documents, rule)
    pages = [
        _page(d, edits, rule, z)
        for d in sorted(documents, key=lambda d: d.document_id)
        if d.view == rule.view and d.pipeline == rule.kept
    ]
    by_stratum: dict[str | None, list[_Page]] = {}
    for page in pages:
        by_stratum.setdefault(page.triage.stratum, []).append(page)
    strata = tuple(
        _stratum(s, by_stratum[s], 1 - rule.confidence)
        for s in sorted(by_stratum, key=lambda s: (s is None, s or ""))
    )
    return Analysis(
        scope="corpus",
        view=rule.view,
        payload=SegmentationTriagePayload(
            metric=rule.metric,
            kept=rule.kept,
            ideal=rule.ideal,
            resegmented=rule.resegmented,
            threshold=rule.threshold,
            confidence=rule.confidence,
            pages=tuple(p.triage for p in pages),
            strata=strata,
        ),
    )


__all__ = ["triage_analysis"]
