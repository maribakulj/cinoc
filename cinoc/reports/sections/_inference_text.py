"""Lecture des payloads ``paired_inference`` et ``rank_analyses`` (couche 7).

Partagé par les mesures clés (l'hypothèse principale de la vue) et la section
d'inférence (les tableaux) : un seul libellé par statut, par motif et par
famille, pour que les deux sections ne se contredisent pas. Tout est une
**lecture** des payloads — aucun recalcul, aucune prose générée : le Δ, les p,
l'IC, n₀ requis et les paires de Nemenyi viennent tels quels de
``evaluation.inference``.

**Aucun verdict.** Une ligne est ``confirmatoire`` (famille déclarée avant
l'expérience), ``exploratoire`` (hors famille : p brute) ou ``non estimable`` ;
ni « significatif » ni son contraire ne qualifie un résultat (``CONTRATS.md``
§ 2.1 d). « Aucun rejet possible » est un fait de la famille (2^(1 − n_nonzero) > α/m),
pas un verdict sur une ligne.
"""

from __future__ import annotations

from collections.abc import Iterator

from cinoc.domain.evaluation import FailurePolicy
from cinoc.evaluation.inference import no_rejection_possible
from cinoc.evaluation.inference_payloads import (
    InferenceFamily,
    NotEstimableReason,
    PairedInferencePayload,
    PairedInferenceRow,
    RankAnalysesPayload,
    RankAnalysisRow,
    RankNotComputed,
)
from cinoc.evaluation.result import RunResult
from cinoc.reports._numbers import localize_decimal
from cinoc.reports.html import localized


def p_text(value: float | None, lang: str) -> str:
    """Une p à quatre décimales ; « < 0,0001 » sous la résolution affichée."""
    if value is None:
        return "—"
    if 0 < value < 0.00005:
        return "&lt; " + localize_decimal("0.0001", lang)
    return localize_decimal(f"{value:.4f}", lang)


def delta_text(value: float | None, lang: str) -> str:
    return "—" if value is None else localize_decimal(f"{value:+.4f}", lang)


def interval_text(row: PairedInferenceRow, lang: str) -> str:
    """« [bas ; haut] » ; un côté non borné s'écrit ∞ (jamais un nombre inventé)."""
    if row.status == "not_estimable":
        return "—"
    low = "−∞" if row.ci_low is None else localize_decimal(f"{row.ci_low:.4f}", lang)
    high = "+∞" if row.ci_high is None else localize_decimal(f"{row.ci_high:.4f}", lang)
    return f"[{low} ; {high}]"


_ROLES = {
    "primary": ("principale", "primary"),
    "secondary": ("secondaire", "secondary"),
}


def role_label(role: str, lang: str) -> str:
    fr, en = _ROLES[role]
    return localized(lang, fr, en)


_REASONS: dict[str, tuple[str, str]] = {
    "hypothesis_denominator": (
        "dénominateur dépendant de la sortie : aucune procédure validée",
        "denominator depends on the output: no validated procedure",
    ),
    "no_macro": (
        "pas de macro (le scalaire dépend de la sortie)",
        "no macro (the scalar depends on the output)",
    ),
    "empty_support": (
        "aucune unité commune aux deux pipelines",
        "no unit common to both pipelines",
    ),
    "zero_reference": (
        "somme des références nulle : le Δ micro n'a pas de dénominateur",
        "zero total reference: the micro Δ has no denominator",
    ),
    "not_in_view": (
        "un pipeline de la paire n'est pas vu par la vue",
        "a pipeline of the pair is not seen by the view",
    ),
}


def reason_text(reason: NotEstimableReason | None, lang: str) -> str:
    if reason is None:
        return ""
    fr, en = _REASONS[reason]
    return localized(lang, fr, en)


def status_label(row: PairedInferenceRow, lang: str) -> str:
    """Le statut d'une ligne : « confirmatoire (famille principale) »,
    « exploratoire (hors famille) » ou « non estimable » (le motif à côté)."""
    if row.status == "confirmatory" and row.family is not None:
        family = role_label(row.family, lang)
        return localized(
            lang, f"confirmatoire (famille {family})", f"confirmatory ({family} family)"
        )
    if row.status == "exploratory":
        return localized(
            lang, "exploratoire (hors famille)", "exploratory (outside the family)"
        )
    return localized(lang, "non estimable", "not estimable")


_RANK_REASONS: dict[str, tuple[str, str]] = {
    "no_difference": (
        "aucune différence entre pipelines sur ces documents",
        "no difference between pipelines over these documents",
    ),
    "empty_support": (
        "aucun document commun à ces pipelines",
        "no document common to these pipelines",
    ),
}


def rank_reason_text(reason: RankNotComputed | None, lang: str) -> str:
    if reason is None:
        return ""
    fr, en = _RANK_REASONS[reason]
    return localized(lang, fr, en)


def omnibus_label(row: RankAnalysisRow, lang: str) -> str:
    """« Wilcoxon signé-rangs » / « Friedman » : le nom de l'analyse de rangs."""
    if row.test == "wilcoxon":
        return localized(lang, "Wilcoxon signé-rangs", "Wilcoxon signed-rank")
    return "Friedman"


def exploratory_label(lang: str) -> str:
    """Une analyse de rangs n'est pas une hypothèse déclarée : exploratoire."""
    return localized(lang, "exploratoire", "exploratory")


def support_name(policy: FailurePolicy, lang: str, *, plural: bool = True) -> str:
    """Les observations que compare une analyse de rangs : « observations
    complètes » sous ``exclude`` ; « observations opérationnelles (échecs notés
    comme une sortie vide) » sous ``empty_page``. C'est le support de l'agrégat
    principal du run : jamais « complètes » quand des échecs y sont notés comme une
    sortie vide (N4)."""
    s = "s" if plural else ""
    if policy == "empty_page":
        return localized(
            lang,
            f"observation{s} opérationnelle{s} (échecs notés comme une sortie vide)",
            f"operational observation{s} (failures scored as empty output)",
        )
    return localized(lang, f"observation{s} complète{s}", f"complete observation{s}")


def clusters_declared(result: RunResult) -> bool:
    """Le corpus du run déclare-t-il des grappes ? L'unité des analyses de rangs est
    alors la grappe (M1), non le document."""
    return any(d.cluster is not None for d in result.documents)


def independence_note(result: RunResult, lang: str) -> str:
    """Sans grappe déclarée, ce que tout test du rapport **suppose** : des pages
    indépendantes. Cinoc ne crée jamais de grappe (il ne sait pas ce qui lie deux
    pages) ; il dit l'hypothèse, pour que 100 pages de deux journaux ne se lisent
    pas comme 100 preuves indépendantes (D-315). Vide quand des grappes sont
    déclarées : l'unité du test est alors la grappe, dite par
    :func:`test_unit_label`."""
    if clusters_declared(result) or len(result.documents) == 0:
        return ""
    txt = localized(
        lang,
        "Unité des tests : le document, <strong>supposé indépendant des "
        "autres</strong>. Aucune grappe n'est déclarée : si des documents "
        "viennent d'une même source (journal, fascicule, manuscrit), déclarez-la "
        "dans <code>cluster</code>, sinon les p et les intervalles sont "
        "optimistes. Les scores par document n'en dépendent pas.",
        "Test unit: the document, <strong>assumed independent of the "
        "others</strong>. No cluster is declared: if documents come from the "
        "same source (newspaper, issue, manuscript), declare it in "
        "<code>cluster</code>, otherwise p-values and intervals are "
        "optimistic. Per-document scores do not depend on it.",
    )
    return f'<p class="muted">{txt}</p>\n'


def test_unit_label(result: RunResult, lang: str) -> str:
    """Ce que décrit le libellé écrit à côté d'une analyse de rangs : le **nombre**
    affiché et l'**unité du test**, dits séparément quand ils diffèrent. Sans grappe,
    la moyenne par document, unité du test. Avec des grappes sous la pondération
    ``cluster``, le macro par grappe (moyenne des grappes) est la valeur de l'unité.
    Sous la pondération ``document``, le nombre est le macro global (moyenne par
    document) alors que le test classe la **somme** des documents de chaque grappe."""
    if not clusters_declared(result):
        return localized(
            lang,
            "moyenne par document (unité du test)",
            "per-document mean (test unit)",
        )
    if any(p.cluster_weighting == "cluster" for p in result.pipelines):
        return localized(
            lang,
            "macro par grappe (unité du test)",
            "per-cluster macro (test unit)",
        )
    return localized(
        lang,
        "moyenne par document ; test sur la grappe, somme de ses documents "
        "(unité du test)",
        "per-document mean; test on the cluster, sum over its documents (test unit)",
    )


def effective_label(n: int, lang: str, *, clustered: bool) -> str:
    """« n=4 grappes » sous grappes déclarées, « n=12 documents » sans grappe :
    l'effectif **du test**, nommé par son unité pour qu'on ne le confonde pas avec
    celui de la moyenne écrite à côté."""
    plural = "s" if n != 1 else ""
    if clustered:
        return localized(lang, f"n={n} grappe{plural}", f"n={n} cluster{plural}")
    return f"n={n} document{plural}"


def support_label(
    n: int, policy: FailurePolicy, lang: str, *, clustered: bool = False
) -> str:
    """« n observations complètes » (ou opérationnelles) : la taille du support ;
    « n grappes » quand l'unité de l'analyse est la grappe."""
    if clustered:
        plural = "s" if n != 1 else ""
        return localized(lang, f"{n} grappe{plural}", f"{n} cluster{plural}")
    return f"{n} {support_name(policy, lang, plural=n != 1)}"


def rank_absence_text(
    row: RankAnalysisRow, lang: str, policy: FailurePolicy, *, clustered: bool = False
) -> str:
    """Pourquoi l'analyse de rangs n'a pas été calculée, avec la taille du support
    qu'elle aurait comparé (vide si elle l'a été)."""
    support = support_label(row.n_documents, policy, lang, clustered=clustered)
    if row.reason == "no_difference":
        return localized(
            lang,
            f"aucune différence entre pipelines sur les {support}",
            f"no difference between pipelines over the {support}",
        )
    if row.reason == "empty_support":
        return localized(
            lang,
            "aucun document commun à ces pipelines",
            "no document common to these pipelines",
        )
    return ""


def paired_rows(result: RunResult) -> Iterator[tuple[str, PairedInferenceRow]]:
    """``(vue, ligne)`` de chaque ligne de chaque payload ``paired_inference``."""
    for analysis in result.analyses:
        payload = analysis.payload
        if isinstance(payload, PairedInferencePayload):
            for row in payload.rows:
                yield analysis.view, row


def global_rank_row(
    result: RunResult, view: str, metric: str
) -> RankAnalysisRow | None:
    """L'analyse de rangs **globale** de (vue, métrique) : celle qui porte sur tous
    les pipelines vus (le Friedman à trois et plus, le Wilcoxon de la paire à
    deux) ; ``None`` sans analyse."""
    best: RankAnalysisRow | None = None
    for analysis in result.analyses:
        payload = analysis.payload
        if analysis.view != view or not isinstance(payload, RankAnalysesPayload):
            continue
        for row in payload.rows:
            if row.metric == metric and (
                best is None or len(row.pipelines) > len(best.pipelines)
            ):
                best = row
    return best


def families(result: RunResult) -> tuple[InferenceFamily, ...]:
    """Les familles déclarées du run (les mêmes dans chaque payload)."""
    for analysis in result.analyses:
        if isinstance(analysis.payload, PairedInferencePayload):
            return analysis.payload.families
    return ()


def family_sentence(result: RunResult, family: InferenceFamily, lang: str) -> str:
    """La famille, sa taille m, le n₀ requis, et ce qu'elle laisse rejetable : « aucun
    rejet possible » ssi, pour **chaque** ligne estimable de la famille, la p minimale
    de SF, 2^(1 − n_nonzero), dépasse α/m (C3) — n_nonzero compte les unités à
    différence non nulle, une page à référence vide non nulle comprise."""
    nonzero = [
        row.n_nonzero
        for _, row in paired_rows(result)
        if row.family == family.role and row.n_nonzero is not None
    ]
    best = max(nonzero, default=0)
    possible = any(not no_rejection_possible(k, family.m) for k in nonzero)
    name = role_label(family.role, lang)
    fr = "un rejet y est possible." if possible else "aucun rejet possible."
    en = "a rejection is possible." if possible else "no rejection is possible."
    return localized(
        lang,
        f"Famille {name} : m = {family.m} hypothèse(s) déclarée(s), n₀ requis = "
        f"{family.n0_required} (⌈1 + log₂(m/α)⌉) ; unités à différence non nulle "
        f"(maximum) : {best} ; p minimale 2^(1 − n) contre α/m : {fr}",
        f"{name.capitalize()} family: m = {family.m} declared hypothesis(es), "
        f"required n₀ = {family.n0_required} (⌈1 + log₂(m/α)⌉); units with a nonzero "
        f"difference (maximum): {best}; minimal p 2^(1 − n) against α/m: {en}",
    )


__all__ = [
    "clusters_declared",
    "effective_label",
    "delta_text",
    "exploratory_label",
    "families",
    "family_sentence",
    "global_rank_row",
    "interval_text",
    "omnibus_label",
    "p_text",
    "paired_rows",
    "rank_absence_text",
    "rank_reason_text",
    "reason_text",
    "role_label",
    "status_label",
    "independence_note",
    "test_unit_label",
    "support_label",
    "support_name",
]
