"""La typologie des zones appariées (D-400) — couche 7 : le tableau, par pipeline, des
types que la sortie donne aux zones de la vérité terrain. Le dessin des pages vit à
part (``_layout_view``), avec lequel ce module partage les libellés.
"""

from __future__ import annotations

from cinoc.evaluation.layout_views import TEXT_TYPES
from cinoc.evaluation.qc_payloads import LayoutViewsPayload
from cinoc.reports._numbers import fmt_pct
from cinoc.reports.html import escape, localized
from cinoc.reports.sections._layout_view import CATEGORY_LABELS, type_label


def type_agreement(payload: LayoutViewsPayload, lang: str) -> str:
    """Le tableau de la typologie des paires : par pipeline, les paires, la part
    dont le type de la sortie est celui de la VT, et les confusions les plus
    fréquentes. Un pipeline qui ne déclare aucun type le dit."""
    by_pipeline: dict[str, list[tuple[str, str, int]]] = {}
    for row in payload.types:
        by_pipeline.setdefault(row.pipeline, []).append(
            (row.truth, row.output, row.count)
        )
    if not by_pipeline:
        return ""
    head = (
        localized(lang, "Pipeline", "Pipeline"),
        localized(lang, "Paires", "Pairs"),
        localized(lang, "Même type", "Same type"),
        localized(lang, "Confusions les plus fréquentes", "Most frequent confusions"),
    )
    rows = []
    for pipeline, cells in sorted(by_pipeline.items()):
        total = sum(n for _, _, n in cells)
        untyped = not any(o in TEXT_TYPES for _, o, _ in cells)
        same = sum(n for t, o, n in cells if t == o)
        confusions = sorted(
            ((n, t, o) for t, o, n in cells if t != o),
            key=lambda x: (-x[0], x[1], x[2]),
        )[:4]
        if untyped:
            share = localized(
                lang, "aucun type de zone de texte", "no text region type"
            )
            detail = ""
        else:
            share = f"{same} ({fmt_pct(same / total, lang)})"
            detail = " ; ".join(
                f"{type_label(CATEGORY_LABELS, t, lang)} → "
                f"{type_label(CATEGORY_LABELS, o, lang)} ({n})"
                for n, t, o in confusions
            )
        rows.append(
            f"<tr><td><code>{escape(pipeline)}</code></td><td>{total}</td>"
            f"<td>{share}</td><td>{detail}</td></tr>"
        )
    return (
        '<table class="data"><thead><tr>'
        + "".join(f"<th>{escape(h)}</th>" for h in head)
        + f"</tr></thead><tbody>{''.join(rows)}</tbody></table>\n"
    )


__all__ = ["type_agreement"]
