"""Section applicabilité : ce qui n'a pas été mesuré, et pourquoi (couche 7).

« Publié veut dire affiché » (D7) : le motif d'une observation non applicable
(``not_in_view``, ``level_absent``, ``no_ground_truth``…) et les qualificatifs
qu'une valeur porte (``unlocalized_reference``, ``unlocalized_hypothesis``,
``order_by_id``, ``frame_mismatch``) sont des faits du ``RunResult``. Pour chaque
vue qui en a, la section les rend **par pipeline**, comptés **en documents** (un
document compte une fois par motif ou qualificatif, quel que soit le nombre de
métriques qui le portent). Une vue
dont **aucune** observation n'est applicable reste visible, avec son motif : elle ne
disparaît jamais du rapport. Absente quand rien n'est non applicable ni qualifié.
Server-side, déterministe, zéro JS.
"""

from __future__ import annotations

from collections import defaultdict

from cinoc.evaluation.result import RunResult
from cinoc.reports.html import escape, localized
from cinoc.reports.section import Html, SectionContext
from cinoc.reports.sections._tables import ordered_unique

#: Motifs et qualificatifs : ``(FR, EN)`` — une phrase chacun, sous le nom publié.
_MEANING: dict[str, tuple[str, str]] = {
    "not_in_view": (
        "aucune étape du pipeline ne rend un type que cette vue note",
        "no step of the pipeline returns a type this view scores",
    ),
    "level_absent": (
        "le niveau lu par la métrique manque pour ce document (vérité terrain ou "
        "sortie non localisée, niveau texte absent, vérité terrain sans ce niveau)",
        "the level the metric reads is missing for this document (unlocalized "
        "ground truth or output, absent text level, ground truth without it)",
    ),
    "no_ground_truth": (
        "le document n'a pas de vérité terrain de ce niveau",
        "the document has no ground truth at this level",
    ),
    "not_transcribed": (
        "la vérité terrain est vide parce que personne ne l'a saisie",
        "the ground truth is empty because nobody typed it",
    ),
    "regions_inherited": (
        "les régions de la sortie viennent de la vérité terrain : rien à mesurer",
        "the output regions come from the ground truth: nothing to measure",
    ),
    "gt_refused": (
        "la vérité terrain refuse la page entière (zones exclues) : non mesurée",
        "the ground truth refuses the whole page (excluded zones): not measured",
    ),
    "unlocalized_reference": (
        "des régions de la vérité terrain sans géométrie exploitable sont hors de la "
        "mesure de structure",
        "ground-truth regions without usable geometry are outside the structure "
        "measure",
    ),
    "unlocalized_hypothesis": (
        "des régions de la sortie sans géométrie exploitable sont hors de la mesure "
        "de structure",
        "output regions without usable geometry are outside the structure measure",
    ),
    "frame_mismatch": (
        "des pages de la vérité terrain et de la sortie n'ont pas les mêmes "
        "proportions (recadrage, page tronquée) : leur mesure de structure les "
        "suppose de même surface et peut être faussée",
        "ground-truth and output pages do not have the same proportions (cropped "
        "or truncated page): their structure measure assumes the same surface and "
        "may be distorted",
    ),
    "order_by_id": (
        "un membre sans géométrie d'un groupe non ordonné a été rangé par "
        "identifiant : la valeur dépend d'un ordre qui n'est pas géométrique",
        "a geometry-less member of an unordered group was ranked by identifier: "
        "the value depends on a non-geometric order",
    ),
}


#: Les qualificatifs (≠ motifs) : ils accompagnent une valeur, ils ne la retirent pas.
_QUALIFIERS = frozenset(
    {"unlocalized_reference", "unlocalized_hypothesis", "order_by_id", "frame_mismatch"}
)


def _documents(n: int) -> str:
    return f"{n} document" + ("s" if n > 1 else "")


class ApplicabilitySection:
    """Motifs de non-applicabilité et qualificatifs, par vue et par pipeline."""

    name = "applicability"
    requires: tuple[str, ...] = ()

    def render(self, result: RunResult, ctx: SectionContext) -> Html | None:
        lang = ctx.lang
        views = ordered_unique(d.view for d in result.documents)
        blocks: list[str] = []
        used: set[str] = set()
        for view in views:
            entries = [d for d in result.documents if d.view == view]
            motives: dict[str, dict[str, set[str]]] = defaultdict(
                lambda: defaultdict(set)
            )
            seen: set[str] = set()
            applicable = total = 0
            for d in entries:
                seen.add(d.pipeline)
                for score in d.scores:
                    total += 1
                    applicable += score.applicability == "applicable"
                    if score.applicability not in (None, "applicable"):
                        motives[d.pipeline][score.applicability].add(d.document_id)
                    for qualifier in score.qualifiers:
                        motives[d.pipeline][qualifier].add(d.document_id)
            if not motives:
                continue
            shown = [
                p for p in ordered_unique(d.pipeline for d in entries) if p in motives
            ]
            blocks.append(f"<h3>{escape(view)}</h3>\n")
            if applicable == 0:
                reasons = escape(
                    ", ".join(
                        sorted(
                            {k for m in motives.values() for k in m} - _QUALIFIERS,
                            key=_order,
                        )
                    )
                )
                blocks.append(
                    '<p class="muted">'
                    + localized(
                        lang,
                        f"Vue « {escape(view)} » : aucune observation applicable "
                        f"sur {total} — motifs : {reasons}.",
                        f"View “{escape(view)}”: no applicable observation out of "
                        f"{total} — reasons: {reasons}.",
                    )
                    + "</p>\n"
                )
            for pipeline in shown:
                parts = []
                for key in sorted(motives[pipeline], key=_order):
                    used.add(key)
                    parts.append(
                        f"<b>{escape(key)}</b> : "
                        f"{_documents(len(motives[pipeline][key]))}"
                    )
                blocks.append(
                    f'<p class="cov-row"><b>{escape(pipeline)}</b> — '
                    + " · ".join(parts)
                    + "</p>\n"
                )
        if not blocks:
            return None
        title = localized(
            lang, "Applicabilité et qualificatifs", "Applicability and qualifiers"
        )
        intro = localized(
            lang,
            '<p class="muted">Ce qui n\'a pas été mesuré, et pourquoi, par vue et par '
            "pipeline. Les nombres sont des <b>documents</b> : un document compte une "
            "fois par motif ou qualificatif, quel que soit le nombre de métriques "
            "qui le portent. Une valeur qualifiée est publiée avec son qualificatif, "
            "jamais sans.</p>\n",
            '<p class="muted">What was not measured, and why, by view and pipeline. '
            "Numbers are <b>documents</b>: a document counts once per reason or "
            "qualifier, whatever the number of metrics carrying it. A qualified "
            "value is published with its qualifier, never without.</p>\n",
        )
        legend = "".join(
            f"<li><b>{escape(key)}</b> : {_MEANING[key][1 if lang == 'en' else 0]}</li>"
            for key in sorted(used, key=_order)
            if key in _MEANING
        )
        return Html(
            f"<h2>{title}</h2>\n{intro}"
            + "".join(blocks)
            + f'<ul class="muted">{legend}</ul>\n'
        )


def _order(key: str) -> tuple[int, str]:
    names = list(_MEANING)
    return (names.index(key) if key in names else len(names), key)


__all__ = ["ApplicabilitySection"]
