"""Comparaison de deux ``RunResult`` (couche 7) → rapport HTML de deltas.

Hors ``Protocol Section`` (qui ne prend qu'**un** résultat) : ``compare`` met deux
runs côte à côte et calcule, par ``(pipeline, vue, métrique)``, le delta
``B − A``. Le rapport reste **autonome** (assembleur ``render_document``).
"""

from __future__ import annotations

from dataclasses import dataclass

from cinoc.evaluation.result import MetricScore, PipelineResult, RunResult
from cinoc.evaluation.run_comparability import ComparabilityIssue, comparability
from cinoc.reports._numbers import fmt
from cinoc.reports.composition_diff import PairedDifference, paired_differences
from cinoc.reports.html import escape, localized, render_document
from cinoc.reports.section import Html
from cinoc.reports.sections._tables import other_quality, other_quality_legend

_Key = tuple[str, str, str]


@dataclass(frozen=True)
class MetricDelta:
    """Valeur d'une métrique dans deux runs + leur écart (``B − A``)."""

    pipeline: str
    view: str
    metric: str
    value_a: float | None
    value_b: float | None
    delta: float | None
    #: Effectifs de chaque côté (*n notés / n attendus* de l'agrégat principal) :
    #: un écart se lit avec ce qui le fonde (``None`` quand le côté n'a pas la
    #: métrique).
    support_a: int | None = None
    support_b: int | None = None
    expected_a: int | None = None
    expected_b: int | None = None


def compare_runs(run_a: RunResult, run_b: RunResult) -> tuple[MetricDelta, ...]:
    """Aligne deux runs par ``(pipeline, vue, métrique)`` et calcule les deltas."""
    index_a = _index(run_a)
    index_b = _index(run_b)
    deltas: list[MetricDelta] = []
    for key in sorted(set(index_a) | set(index_b)):
        score_a = index_a.get(key)
        score_b = index_b.get(key)
        value_a = None if score_a is None else score_a.value
        value_b = None if score_b is None else score_b.value
        delta = (
            value_b - value_a
            if value_a is not None and value_b is not None
            else None
        )
        deltas.append(
            MetricDelta(
                pipeline=key[0],
                view=key[1],
                metric=key[2],
                value_a=value_a,
                value_b=value_b,
                delta=delta,
                support_a=None if score_a is None else score_a.support,
                support_b=None if score_b is None else score_b.support,
                expected_a=None if score_a is None else score_a.expected,
                expected_b=None if score_b is None else score_b.expected,
            )
        )
    return tuple(deltas)


def _index(result: RunResult) -> dict[_Key, MetricScore]:
    return {
        (pipeline.pipeline, pipeline.view, score.metric): score
        for pipeline in result.pipelines
        for score in result.principal_aggregate(pipeline)
    }


def _format(value: float | None, lang: str, spec: str = ".4f") -> str:
    """Décimale localisée (D22 du pilote : « 0,3000 » en français)."""
    return "—" if value is None else fmt(value, lang, spec)


def _side(result: RunResult, source: str | None) -> str:
    """Ce qui distingue un côté : son ``run_id``, puis le **nom** du fichier
    (jamais un chemin local, D5) et l'heure de début — deux runs d'une même
    spec relancée portent le même ``run_id`` (D22)."""
    started = result.manifest.started_at.strftime("%Y-%m-%d %H:%M UTC")
    detail = ", ".join(x for x in (source, started) if x)
    return f"{escape(result.manifest.run_id)} ({escape(detail)})"


def _policy(result: RunResult, lang: str) -> str:
    """La politique d'échec d'un run et la **qualité** que mesure son agrégat
    principal : ``exclude`` → conditionnelle, ``empty_page`` → opérationnelle."""
    policy = result.manifest.failure_policy
    quality = (
        localized(lang, "conditionnelle", "conditional")
        if policy == "exclude"
        else localized(lang, "opérationnelle", "operational")
    )
    label = localized(lang, "politique", "policy")
    word = localized(lang, "qualité", "quality")
    return f"{label} <code>{escape(policy)}</code> ({word} {quality})"


def _cell(result: RunResult, delta: MetricDelta, value: float | None, lang: str) -> str:
    """La valeur d'un côté et, quand elle diffère du principal, l'autre qualité
    **de ce run** avec sa couverture (B3, N11) : sans elle, rien ne dit ce que
    mesurait chaque côté."""
    entry: PipelineResult | None = next(
        (
            p
            for p in result.pipelines
            if (p.pipeline, p.view) == (delta.pipeline, delta.view)
        ),
        None,
    )
    other = (
        "" if entry is None else other_quality(result, entry, delta.metric, lang)
    )
    return f'<td class="num">{_format(value, lang)}{other}</td>'


def _legend(run_a: RunResult, run_b: RunResult, lang: str) -> str:
    """La légende de l'autre qualité : une seule phrase si les deux runs ont la
    même politique, une par côté sinon (chaque côté a son principal)."""
    if run_a.manifest.failure_policy == run_b.manifest.failure_policy:
        return f'<p class="muted">{other_quality_legend(run_a, lang)}</p>\n'
    return (
        f'<p class="muted">A — {other_quality_legend(run_a, lang)}</p>\n'
        f'<p class="muted">B — {other_quality_legend(run_b, lang)}</p>\n'
    )


def _comparability_warning(run_a: RunResult, run_b: RunResult, lang: str) -> str:
    """Ce qui distingue les deux runs au-delà de leurs pipelines
    (``evaluation.run_comparability``, la définition que lit aussi l'agent) : un Δ ne
    se lit comme un écart de pipeline que si rien de cela ne diffère."""
    items = [comparability_text(issue, lang) for issue in comparability(run_a, run_b)]
    return "".join(f"<p><strong>{item}</strong></p>\n" for item in items)


def comparability_text(issue: ComparabilityIssue, lang: str) -> str:
    if issue.kind == "failure_policy":
        # Deux politiques : deux qualités, un CER conditionnel contre un CER
        # opérationnel passerait pour un écart de pipeline (N11).
        return localized(
            lang,
            "Attention : les deux runs n'ont pas la même politique d'échec. Leurs "
            "valeurs mesurent deux qualités différentes (conditionnelle : "
            "observations complètes ; opérationnelle : échecs notés comme une "
            "sortie vide) ; un Δ ci-dessous n'est pas un écart de pipeline.",
            "Warning: the two runs do not share the same failure policy. Their "
            "values measure two different qualities (conditional: complete "
            "observations; operational: failures scored as empty output); a Δ "
            "below is not a pipeline gap.",
        )
    if issue.kind == "corpus":
        return localized(
            lang,
            "Attention : les deux runs ne portent pas sur le même corpus (identités "
            "différentes : images ou vérités terrain) ; un Δ mêle le changement de "
            "corpus à celui des pipelines.",
            "Warning: the two runs are not on the same corpus (different "
            "identities: images or ground truths); a Δ mixes the change of corpus "
            "with that of the pipelines.",
        )
    if issue.kind == "corpus_unknown":
        return localized(
            lang,
            "Attention : un des runs ne publie pas l'identité de son corpus ; "
            "rien n'établit que les deux portent sur les mêmes pages.",
            "Warning: one of the runs does not publish its corpus identity; "
            "nothing establishes that both are on the same pages.",
        )
    if issue.kind == "protocol":
        return localized(
            lang,
            "Attention : les deux runs n'ont pas le même protocole de mesure "
            "(vues, métriques, profils ou code du calcul) ; les mêmes sorties "
            "pourraient y donner d'autres chiffres.",
            "Warning: the two runs do not share the same measurement protocol "
            "(views, metrics, profiles or scoring code); the same outputs could "
            "give other figures.",
        )
    view = escape(issue.view or "")
    return localized(
        lang,
        f"Attention : la vue « {view} » n'a pas la même définition dans A et B "
        "(profil ou métriques) ; ses Δ ne comparent pas la même mesure.",
        f"Warning: view “{view}” is not defined the same way in A and B (profile "
        "or metrics); its Δ do not compare the same measure.",
    )


def _composition_warning(paires: tuple[PairedDifference, ...], lang: str) -> str:
    """Les chaînes appariées par leur nom qui ne sont pas composées pareil :
    leur delta mêle l'effet de ces réglages au changement qu'on croit lire."""
    if not paires:
        return ""
    items = "".join(
        f"<li><strong>{escape(p.pipeline)}</strong> — "
        + " · ".join(
            f"<code>{escape(d.label())}</code> : {escape(d.value_a or '—')} → "
            f"{escape(d.value_b or '—')}"
            for d in p.differences
        )
        + "</li>"
        for p in paires
    )
    chapeau = localized(
        lang,
        "Attention : ces chaînes sont appariées par leur nom, mais n'ont pas la "
        "même composition dans A et B ; leur Δ mêle l'effet de ces différences "
        "(A → B) :",
        "Warning: these pipelines are paired by name, but do not have the same "
        "composition in A and B; their Δ mixes in the effect of these "
        "differences (A → B):",
    )
    return f"<p><strong>{chapeau}</strong></p>\n<ul>{items}</ul>\n"


def render_comparison(
    run_a: RunResult,
    run_b: RunResult,
    *,
    lang: str = "fr",
    source_a: str | None = None,
    source_b: str | None = None,
) -> str:
    """Rend un rapport HTML autonome des deltas entre deux runs (FR ou EN).

    ``source_a`` / ``source_b`` : le nom du fichier lu de chaque côté."""
    rows = "".join(
        f"<tr><td>{escape(delta.pipeline)}</td><td>{escape(delta.view)}</td>"
        f"<td>{escape(delta.metric)}</td>"
        f"{_cell(run_a, delta, delta.value_a, lang)}"
        f"{_cell(run_b, delta, delta.value_b, lang)}"
        f'<td class="num">{_format(delta.delta, lang, "+.4f")}</td></tr>'
        for delta in compare_runs(run_a, run_b)
    )
    # NB : le sens « mieux » dépend de la métrique. Les métriques livrées
    # (CER/WER/MER) sont **toutes** des taux d'erreur → on l'annonce explicitement
    # plutôt qu'en supposant l'universalité. Porter `higher_is_better` jusque dans
    # `RunResult` est différé tant qu'aucune métrique « plus haut = mieux » n'existe.
    note = localized(
        lang,
        "taux d'erreur CER/WER/MER : Δ &lt; 0 = amélioration",
        "CER/WER/MER error rates: Δ &lt; 0 = improvement",
    )
    head = localized(
        lang,
        "<th>Pipeline</th><th>Vue</th><th>Métrique</th>",
        "<th>Pipeline</th><th>View</th><th>Metric</th>",
    )
    body = Html(
        f'<p class="muted">A = {_side(run_a, source_a)}, {_policy(run_a, lang)} · '
        f"B = {_side(run_b, source_b)}, {_policy(run_b, lang)} · "
        f"Δ = B − A ({note}).</p>\n"
        + _comparability_warning(run_a, run_b, lang)
        + _composition_warning(paired_differences(run_a.manifest, run_b.manifest), lang)
        + f"<table>\n<thead><tr>{head}"
        + "<th>A</th><th>B</th><th>Δ</th></tr></thead>\n"
        + f"<tbody>{rows}</tbody>\n</table>\n"
        + _legend(run_a, run_b, lang)
    )
    title = localized(
        lang, "Cinoc — comparaison de runs", "Cinoc — run comparison"
    )
    return render_document(title, body, lang=lang)


__all__ = ["MetricDelta", "comparability_text", "compare_runs", "render_comparison"]
