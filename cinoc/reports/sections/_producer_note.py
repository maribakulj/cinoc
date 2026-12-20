"""Le producteur de la vérité terrain, dit à côté des scores (couche 7).

Une chaîne dont une étape emploie le producteur déclaré de la vérité terrain (ou sa
famille) est avantagée par construction : ses scores ne se lisent pas comme ceux des
autres. La règle est celle de ``evaluation.producer`` (le même code que
``cinoc run --check``) ; le rapport la relit du manifeste, sans rien stocker de plus.
"""

from __future__ import annotations

from cinoc.evaluation.producer import ProducerMatch, producer_matches
from cinoc.evaluation.result import RunResult
from cinoc.reports.html import escape, localized


def producer_matches_of(result: RunResult) -> dict[str, ProducerMatch]:
    """``{pipeline : correspondance}`` des chaînes du run qui emploient le
    producteur de la VT ; vide sans corpus au manifeste ou sans déclaration."""
    corpus = result.manifest.corpus
    if corpus is None:
        return {}
    matches = producer_matches(
        corpus.transcription,
        result.manifest.pipeline_specs,
        result.manifest.adapter_kwargs,
    )
    return {m.pipeline: m for m in matches}


def producer_mark(match: ProducerMatch | None, lang: str) -> str:
    """Le repère à côté du nom d'une chaîne ; ``""`` si elle n'est pas concernée."""
    if match is None:
        return ""
    tip = localized(
        lang,
        "même producteur que la VT : avantagé par construction",
        "same producer as the ground truth: advantaged by construction",
    )
    return f' <span class="flagged" title="{escape(tip)}">⚠</span>'


def producer_note(result: RunResult, pipelines: set[str], lang: str) -> str:
    """Le paragraphe d'avertissement des chaînes de ``pipelines`` concernées."""
    matches = [
        m for m in producer_matches_of(result).values() if m.pipeline in pipelines
    ]
    corpus = result.manifest.corpus
    if not matches or corpus is None or corpus.transcription is None:
        return ""
    producer = corpus.transcription.producer
    if producer is None:
        return ""
    who = escape(producer.name)
    items = "".join(
        "<li>"
        + localized(
            lang,
            f"<strong>{escape(m.pipeline)}</strong> emploie "
            f"<code>{escape(m.found_in)}</code>, reconnu par "
            f"« {escape(m.declared)} »",
            f"<strong>{escape(m.pipeline)}</strong> uses "
            f"<code>{escape(m.found_in)}</code>, matched by "
            f"“{escape(m.declared)}”",
        )
        + "</li>"
        for m in matches
    )
    head = localized(
        lang,
        f"<strong>Même producteur que la vérité terrain ({who}) : avantagé par "
        "construction.</strong> Une vérité terrain produite par un modèle avantage "
        "ce modèle et sa famille ; ces scores ne se lisent pas comme ceux des "
        "autres chaînes. Règle : le nom déclaré est une sous-chaîne (sans casse) de "
        "l'adapter ou du modèle d'une étape.",
        f"<strong>Same producer as the ground truth ({who}): advantaged by "
        "construction.</strong> A ground truth produced by a model favours that "
        "model and its family; these scores do not read like the other "
        "pipelines'. Rule: the declared name is a substring (case-insensitive) of "
        "a step's adapter or model.",
    )
    return f'<p class="muted">{head}</p>\n<ul class="muted">{items}</ul>\n'


__all__ = ["producer_mark", "producer_matches_of", "producer_note"]
