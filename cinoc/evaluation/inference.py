"""Inférence **conditionnelle** : SF, Holm sur les familles déclarées, rangs.

Rien ici n'est une garantie métrologique (``CONTRATS.md`` § 2.1 d). Une p ou un IC
n'est **confirmatoire** que si la comparaison appartient à une famille déclarée
par la spec avant l'expérience (B4), si la procédure est validée pour la famille
de métriques (SF, permutation des rangs), et si ses conditions sont remplies.
Sinon la ligne est « exploratoire » (procédure validée, hors famille : p non
corrigée) ou « non estimable » (aucune procédure validée : le Δ ponctuel reste
publié). Aucune famille exhaustive par défaut.

**Une ligne = une comparaison** (vue, métrique, estimande, paire de pipelines),
Δ = A − B sur le support **apparié** de la paire :

- *micro* — Σ(e_A − e_B)/Σ n sur D^μ_AB. SF s'applique quand le dénominateur est
  fixé par la **référence** (``DocumentMetric.terms`` : taux d'édition, texte par
  région, rappels, proportions à dénominateur de référence) ; pour les exactitudes,
  F1, MER, cMER, précisions, ``unanchored_trigrams``, ``air`` et τ, le dénominateur
  ou la finalisation dépend de la sortie : « non estimable » (B9c) ;
- *macro* — moyenne des différences de scalaires sur D^M_AB (fixé par la
  référence) ; SF s'applique à toute métrique qui a un macro.

**Unités.** Le document, ou la grappe déclarée par le corpus (B3) : SF échange A et
B par unité, les unités sont triées par le plus petit id de document de leur grappe
(A8, A10) ; une répétition n'est jamais une unité. Macro sous grappes : la
pondération ``cluster`` donne à l'unité la moyenne des différences de ses documents,
la pondération ``document`` leur somme (n_g = leur nombre).

**Holm** corrige **chaque** famille déclarée (principale, secondaire) au niveau α
(Q1) ; une ligne non estimable y garde sa place, avec p = 1. La taille m de la
famille est celle de la **déclaration**, indépendante des résultats (A9).

Les **analyses de rangs** (``evaluation.rank_analyses``) ont leur propre payload,
calculé sur les mêmes observations.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

import numpy as np

from cinoc.domain.evaluation import (
    Hypothesis,
    InferenceEstimand,
    InferenceFamilies,
    MetricCategory,
)
from cinoc.evaluation.aggregation import ClusterKey
from cinoc.evaluation.analysis import Analysis
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.inference_payloads import (
    FamilyRole,
    InferenceFamily,
    NotEstimableReason,
    PairedInferencePayload,
    PairedInferenceRow,
)
from cinoc.evaluation.metric import DocumentMetric
from cinoc.evaluation.sign_flip import ALPHA, MIN_DRAWS, draws_for, sign_flip
from cinoc.evaluation.statistics import (
    Counts,
    Proportion,
    combine,
    reference_defines,
    reference_size,
)


@dataclass(frozen=True)
class MetricSeries:
    """Les observations de l'agrégat **principal** d'une (vue × métrique), alignées
    sur le corpus : complètes sous ``exclude``, opérationnelles sous ``empty_page``
    — le Δ, son test et le tri ont ainsi le même support (D10)."""

    view: str
    metric: DocumentMetric
    #: Les pipelines que la vue voit, dans l'ordre du manifeste.
    pipelines: tuple[str, ...]
    stats: Mapping[str, Sequence[Counts | None]]

    @property
    def established(self) -> bool:
        return self.metric.spec.category is MetricCategory.ESTABLISHED


@dataclass(frozen=True)
class CorpusUnits:
    """Les documents du corpus et leurs grappes : les unités de SF (B3)."""

    document_ids: Sequence[str]
    #: La clé de grappe de chaque document (un document sans grappe est la sienne).
    clusters: Sequence[ClusterKey]
    #: ``cluster`` ou ``document`` : la pondération du macro sous grappes.
    weighting: str
    #: Le corpus déclare-t-il des grappes (l'unité publiée est alors ``cluster``) ?
    declared: bool

    def groups(self, support: Sequence[int]) -> list[list[int]]:
        """Les documents de ``support`` regroupés par grappe, les grappes triées par
        le plus petit id de document **du corpus** (jamais par leur nom, ni par ce
        qu'un pipeline a produit)."""
        first: dict[ClusterKey, str] = {}
        for index, key in enumerate(self.clusters):
            known = first.get(key)
            if known is None or self.document_ids[index] < known:
                first[key] = self.document_ids[index]
        by_key: dict[ClusterKey, list[int]] = {}
        for index in support:
            by_key.setdefault(self.clusters[index], []).append(index)
        return [by_key[key] for key in sorted(by_key, key=lambda k: first[k])]


@dataclass(frozen=True)
class InferencePlan:
    """Ce que la spec et la demande font calculer, résolu avant tout calcul."""

    families: InferenceFamilies | None
    exploratory: bool
    seed: int
    draws: int


def plan_of(families: InferenceFamilies | None, *, exploratory: bool) -> InferencePlan:
    """Graine et nombre de tirages : B = max(9 999, ⌈m/α⌉ − 1), m = la plus grande
    famille déclarée (le plus petit seuil de Holm, α/m, doit rester atteignable)."""
    largest = (
        0 if families is None else max(len(families.primary), len(families.secondary))
    )
    return InferencePlan(
        families,
        exploratory,
        0 if families is None else families.seed,
        draws_for(largest),
    )


def holm_adjusted(p_values: Sequence[float]) -> tuple[float, ...]:
    """p corrigées de Holm, dans l'ordre d'entrée (monotones, plafonnées à 1).

    p̃₍ᵢ₎ = max_{j ≤ i} min(1, (m − j + 1)·p₍ⱼ₎) sur les p triées croissantes ;
    rejeter H₍ᵢ₎ quand p̃₍ᵢ₎ < α équivaut à la procédure descendante de Holm.
    """
    m = len(p_values)
    order = sorted(range(m), key=lambda i: (p_values[i], i))
    adjusted = [0.0] * m
    running = 0.0
    for position, index in enumerate(order):
        running = max(running, min(1.0, (m - position) * p_values[index]))
        adjusted[index] = running
    return tuple(adjusted)


def required_units(family_size: int, alpha: float = ALPHA) -> int:
    """n₀ = ⌈1 + log₂(m/α)⌉ : en dessous, aucun rejet n'est possible dans une
    famille de taille m (SF a p ≥ 2^(1 − n) et Holm exige α/m)."""
    return math.ceil(1 + math.log2(family_size / alpha))


def no_rejection_possible(n_nonzero: int, family_size: int) -> bool:
    """« Aucun rejet possible » pour une ligne : la p minimale de SF, 2^(1 − n_nonzero)
    (C3), dépasse le seuil de Holm α/m. Exact (entiers) : α/m < 2^(1 − n) ⇔ m >
    α·2^(n − 1)."""
    level = Fraction(ALPHA).limit_denominator(10**6)
    return family_size > level * 2 ** max(n_nonzero - 1, 0) if n_nonzero else True


# --------------------------------------------------------------------------
# Une ligne de paired_inference
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class _Row:
    """Une ligne calculée, sans p corrigée (Holm vient après toutes les lignes)."""

    view: str
    fields: dict[str, Any]
    #: La p que Holm voit : celle de SF, ou 1 pour une ligne non estimable.
    holm_input: float
    family: FamilyRole | None


def _kish(sizes: Sequence[int | None]) -> float | None:
    """(Σ r)² / Σ r² : le nombre effectif d'unités d'une quantité de référence."""
    if not sizes or any(size is None for size in sizes):
        return None
    values = np.asarray(sizes, dtype=np.float64)
    squares = float((values**2).sum())
    return None if squares == 0 else float(values.sum() ** 2 / squares)


def _reference_of(metric: DocumentMetric, stat: Counts) -> int | None:
    """La quantité de référence d'une statistique ; ``None`` pour une proportion
    dont le total est celui de la **sortie** (aucun macro : le total n'est pas fixé
    par la référence)."""
    if isinstance(stat, Proportion) and not metric.macro:
        return None
    return reference_size(stat)


def _group_reference(
    metric: DocumentMetric, stats: Sequence[Counts | None], group: Sequence[int]
) -> int | None:
    """La quantité de référence d'une unité : la somme de celle de ses documents."""
    parts = [_reference_of(metric, stats[i]) for i in group]  # type: ignore[arg-type]
    return None if None in parts else sum(parts)  # type: ignore[arg-type]


def _row(
    series: MetricSeries,
    estimand: InferenceEstimand,
    pair: tuple[str, str],
    corpus: CorpusUnits,
    plan: InferencePlan,
    family: FamilyRole | None,
) -> _Row:
    """La ligne de (vue, métrique, estimande, paire) : Δ ponctuel, et SF si une
    procédure validée s'applique."""
    metric = series.metric
    a, b = pair
    fields: dict[str, Any] = {
        "metric": metric.name,
        "estimand": estimand,
        "pair": pair,
        "unit": "cluster" if corpus.declared else "document",
        "family": family,
    }

    def refuse(
        reason: NotEstimableReason,
        *,
        delta: float | None = None,
        n_units: int = 0,
        n_eff_ref: float | None = None,
    ) -> _Row:
        fields.update(
            delta=delta,
            status="not_estimable",
            reason=reason,
            p=None,
            ci_low=None,
            ci_high=None,
            n_units=n_units,
            n_nonzero=None,
            n_eff_ref=n_eff_ref,
            n_draws=None,
            seed=None,
        )
        return _Row(series.view, fields, 1.0, family)

    if a not in series.stats or b not in series.stats:
        return refuse("not_in_view")
    stats_a, stats_b = series.stats[a], series.stats[b]
    common = [
        i
        for i in range(len(corpus.document_ids))
        if stats_a[i] is not None and stats_b[i] is not None
    ]
    if estimand == "macro":
        if not metric.macro:
            return refuse("no_macro")
        support = [i for i in common if reference_defines(stats_a[i])]  # type: ignore[arg-type]
    else:
        support = common
    groups = corpus.groups(support)
    references = [_group_reference(metric, stats_a, group) for group in groups]
    n_eff_ref = _kish(references)
    if not groups:
        return refuse("empty_support")

    # Δ ponctuel et unités (e_g, n_g) de r_g(δ) = e_g − δ·n_g.
    if estimand == "micro":
        delta, units = _micro_units(metric, stats_a, stats_b, support, groups)
        if metric.terms is None:
            return refuse(
                "hypothesis_denominator",
                delta=delta,
                n_units=len(groups),
                n_eff_ref=n_eff_ref,
            )
        if sum(n for _, n in units) == 0:
            return refuse(
                "zero_reference", n_units=len(groups), n_eff_ref=n_eff_ref
            )
    else:
        delta, units = _macro_units(metric, stats_a, stats_b, groups, corpus.weighting)
    result = sign_flip(
        [e for e, _ in units],
        [n for _, n in units],
        seed=plan.seed,
        draws=plan.draws,
    )
    fields.update(
        delta=delta,
        status="confirmatory" if family is not None else "exploratory",
        reason=None,
        p=result.p,
        ci_low=result.ci_low,
        ci_high=result.ci_high,
        n_draws=result.n_draws,
        seed=None if result.n_draws is None else plan.seed,
        n_units=len(groups),
        # C3 : la p minimale de SF vaut 2^(1 − n_nonzero) ; une unité à n_d = 0 et
        # e_d ≠ 0 compte (elle entre dans la loi).
        n_nonzero=sum(1 for e, _ in units if e != 0),
        n_eff_ref=n_eff_ref,
    )
    return _Row(series.view, fields, result.p, family)


def _micro_units(
    metric: DocumentMetric,
    stats_a: Sequence[Counts | None],
    stats_b: Sequence[Counts | None],
    support: Sequence[int],
    groups: Sequence[Sequence[int]],
) -> tuple[float | None, list[tuple[Fraction, Fraction]]]:
    """Δ micro ponctuel et unités (Σ_g (e_A − e_B), Σ_g n) ; sans ``terms`` (le
    dénominateur dépend de la sortie), seul le Δ est rendu : la différence des
    finalisations de la somme des statistiques de chaque pipeline."""
    if metric.terms is None:
        sums = [
            combine([s[i] for i in support])  # type: ignore[misc]
            for s in (stats_a, stats_b)
        ]
        values = [None if c is None else metric.finalize(c).value for c in sums]
        delta = None if None in values else values[0] - values[1]  # type: ignore[operator]
        return delta, []
    units: list[tuple[Fraction, Fraction]] = []
    for group in groups:
        error = denominator = 0
        for i in group:
            ea, na = metric.terms(stats_a[i])
            eb, nb = metric.terms(stats_b[i])
            if na != nb:
                raise EvaluationError(
                    f"{metric.name} : le dénominateur de référence diffère d'un "
                    "pipeline à l'autre (document de la paire apparié)."
                )
            error += ea - eb
            denominator += na
        units.append((Fraction(error), Fraction(denominator)))
    total_e = sum(e for e, _ in units)
    total_n = sum(n for _, n in units)
    return (float(total_e / total_n) if total_n else None), units


def _macro_units(
    metric: DocumentMetric,
    stats_a: Sequence[Counts | None],
    stats_b: Sequence[Counts | None],
    groups: Sequence[Sequence[int]],
    weighting: str,
) -> tuple[float | None, list[tuple[Fraction, Fraction]]]:
    """Δ macro ponctuel et unités de SF sur D^M_AB : d_g = moyenne (pondération
    ``cluster``, n_g = 1) ou somme (pondération ``document``, n_g = nombre de
    documents) des différences exactes de scalaires de la grappe."""
    total = Fraction(0)
    count = Fraction(0)
    units: list[tuple[Fraction, Fraction]] = []
    for group in groups:
        differences = []
        for i in group:
            exact_a = metric.finalize(stats_a[i]).exact
            exact_b = metric.finalize(stats_b[i]).exact
            if exact_a is None or exact_b is None:
                raise EvaluationError(
                    f"{metric.name} : scalaire indéfini sur D^M (référence non vide)."
                )
            differences.append(exact_a - exact_b)
        by_cluster = weighting == "cluster"
        value = sum(differences, Fraction(0)) / (len(differences) if by_cluster else 1)
        weight = Fraction(1 if by_cluster else len(differences))
        total += value
        count += weight
        units.append((value, weight))
    return float(total / count), units


# --------------------------------------------------------------------------
# paired_inference : les familles, Holm, les lignes exploratoires
# --------------------------------------------------------------------------


def paired_inference_analyses(
    series: Sequence[MetricSeries], corpus: CorpusUnits, plan: InferencePlan
) -> list[Analysis]:
    """Un payload ``paired_inference`` par vue qui a des lignes.

    Les lignes sont d'abord celles des hypothèses **déclarées** (principales puis
    secondaires, dans l'ordre de la spec), corrigées par Holm famille par famille ;
    puis, si la demande l'exige (``plan.exploratory``), toutes les autres
    comparaisons des métriques établies, exploratoires (p brute).
    """
    by_key = {(s.view, s.metric.name): s for s in series}
    families = plan.families
    declared: list[tuple[FamilyRole, Hypothesis]] = []
    if families is not None:
        declared = [("primary", h) for h in families.primary] + [
            ("secondary", h) for h in families.secondary
        ]
    rows: list[_Row] = []
    for role, hypothesis in declared:
        found = by_key.get((hypothesis.view, hypothesis.metric))
        if found is None:
            raise EvaluationError(
                f"hypothèse sur ({hypothesis.view!r}, {hypothesis.metric!r}) : "
                "aucune observation (vue ou métrique inconnue du run)."
            )
        rows.append(
            _row(found, hypothesis.estimand, hypothesis.pair, corpus, plan, role)
        )
    taken = {h.comparison for _, h in declared}
    if plan.exploratory:
        for s in series:
            if not s.established:
                continue
            for estimand in ("micro", "macro"):
                for pair in itertools.combinations(s.pipelines, 2):
                    key = (s.view, s.metric.name, estimand, frozenset(pair))
                    if key not in taken:
                        rows.append(_row(s, estimand, pair, corpus, plan, None))  # type: ignore[arg-type]
    if not rows:
        return []
    adjusted = _holm_by_family(rows)
    published = tuple(
        InferenceFamily(
            role=role,
            m=len(members),
            n0_required=required_units(len(members)),
            members=members,
        )
        for role, members in (
            ("primary", families.primary if families else ()),
            ("secondary", families.secondary if families else ()),
        )
        if members
    )
    out: list[Analysis] = []
    for view in dict.fromkeys(row.view for row in rows):
        view_rows = tuple(
            PairedInferenceRow(**row.fields, p_holm=adjusted.get(id(row)))
            for row in rows
            if row.view == view
        )
        out.append(
            Analysis(
                scope="corpus",
                view=view,
                payload=PairedInferencePayload(
                    alpha=ALPHA, rows=view_rows, families=published
                ),
            )
        )
    return out


def _holm_by_family(rows: Sequence[_Row]) -> dict[int, float]:
    """La p corrigée de chaque ligne **confirmatoire**, Holm famille par famille
    (m = taille déclarée ; une ligne non estimable y compte pour p = 1)."""
    adjusted: dict[int, float] = {}
    for role in ("primary", "secondary"):
        members = [row for row in rows if row.family == role]
        for row, p in zip(
            members, holm_adjusted([r.holm_input for r in members]), strict=True
        ):
            if row.fields["status"] == "confirmatory":
                adjusted[id(row)] = p
    return adjusted


__all__ = [
    "ALPHA",
    "MIN_DRAWS",
    "CorpusUnits",
    "MetricSeries",
    "holm_adjusted",
    "no_rejection_possible",
    "paired_inference_analyses",
    "plan_of",
    "required_units",
]
