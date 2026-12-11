"""Section « Segmentation » du contrôle qualité (QC segmentation Q9a, D-329) —
couche 7, lecture pure du ``RunResult``.

Trois blocs, chacun présent seulement si son analyse l'est :

- **Tri des pages** (``segmentation_triage``) : la règle, écrite telle que la spec
  l'a déclarée ; par strate, les effectifs de chaque étiquette, le coût médian et le
  coût de la strate avec son intervalle par document ; la distribution des coûts
  (histogramme d'un point de CER par barre) ; les pages les plus coûteuses.
- **Erreurs de segmentation** (``region_attribution``) : par chaîne, les lignes de la
  VT manquées, coupées, fusionnées, traversantes, et le CER des régions ; quand la
  règle de tri nomme les chaînes gardée et idéale, le **coût de chaque type
  d'erreur** — sur les régions où la chaîne gardée le commet, CER(gardée) −
  CER(idéale) sur les mêmes caractères.
- **Régions manquées par type** (``region_types``) : par chaîne et type déclaré.
- **Superpositions** (``segmentation_overlays``, Q9b, D-330) : les lignes de la VT,
  de la chaîne gardée et de la resegmentation, sur les pages les plus coûteuses — un
  chemin SVG par calque (le moins d'octets), sur la vignette de la page quand le
  rapport en a une.
- **Typologie des zones appariées** (``layout_views``, D-400) : par pipeline, la
  part des paires dont la sortie déclare le type de la VT, et les confusions les
  plus fréquentes. Les zones elles-mêmes sont dessinées dans la fiche de chaque
  page (``_layout_view``).

Aucune prose générée : des nombres, et des libellés fixes. Les coûts sont en
**points** de CER (0,02 = 2 points).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

from cinoc.evaluation.qc_payloads import (
    OverlayLayer,
    PageOverlay,
    PageTriage,
    RegionAttribution,
    RegionAttributionPayload,
    RegionTypesPayload,
    SegmentationOverlaysPayload,
    SegmentationTriagePayload,
)
from cinoc.evaluation.result import RunResult
from cinoc.reports._numbers import localize_decimal
from cinoc.reports.html import escape, localized
from cinoc.reports.section import Html, SectionContext
from cinoc.reports.sections._layout_types import type_agreement
from cinoc.reports.sections._layout_view import layout_views
from cinoc.reports.svg import bar_series

#: Pages les plus coûteuses listées, et barres de l'histogramme au plus.
TOP_PAGES = 10
MAX_BINS = 40

_LABELS = {
    "keep": ("garder", "keep"),
    "resegment": ("resegmenter", "resegment"),
    "undetermined": ("indéterminé", "undetermined"),
    "unmeasured": ("non mesurée", "unmeasured"),
}
#: Types d'erreur de la matrice : (attribut, fr, en). « aucune » : la région n'en a
#: aucun des quatre.
_ERRORS = (
    ("missed", "manquées", "missed"),
    ("split", "coupées", "split"),
    ("merged", "fusionnées", "merged"),
    ("crossing", "traversantes", "crossing"),
)


def _pts(value: float | None, lang: str) -> str:
    if value is None:
        return "—"
    return localize_decimal(f"{value * 100:.2f}", lang)


def _int(value: int) -> str:
    return str(value)


def _share(count: int, total: int, lang: str) -> str:
    if total == 0:
        return "—"
    return localize_decimal(f"{100 * count / total:.1f}", lang) + " %"


def _table(head: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    th = "".join(f"<th>{h}</th>" for h in head)
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )
    return (
        f'<div class="table-scroll"><table class="data"><thead><tr>{th}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>\n"
    )


def _label(name: str, lang: str) -> str:
    fr, en = _LABELS[name]
    return localized(lang, fr, en)


def _rule(p: SegmentationTriagePayload, lang: str) -> str:
    reseg = (
        localized(
            lang,
            f" ; gain de la resegmentation : <code>{escape(p.resegmented)}</code>",
            f"; resegmentation gain: <code>{escape(p.resegmented)}</code>",
        )
        if p.resegmented
        else ""
    )
    level = localize_decimal(f"{p.confidence * 100:g}", lang)
    return localized(
        lang,
        f"<p>Coût d'une page : <code>{escape(p.metric)}</code>(<code>"
        f"{escape(p.kept)}</code>) − <code>{escape(p.metric)}</code>(<code>"
        f"{escape(p.ideal)}</code>){reseg}. Resegmenter au-delà de "
        f"<b>{_pts(p.threshold, lang)} points</b>, bornes au niveau {level} %. Les "
        "bornes d'une page traitent ses caractères comme indépendants : elles sont "
        "optimistes. L'intervalle d'une strate est calculé par document.</p>\n",
        f"<p>Page cost: <code>{escape(p.metric)}</code>(<code>{escape(p.kept)}"
        f"</code>) − <code>{escape(p.metric)}</code>(<code>{escape(p.ideal)}"
        f"</code>){reseg}. Resegment above <b>{_pts(p.threshold, lang)} points"
        f"</b>, bounds at the {level} % level. A page's bounds treat its characters "
        "as independent: they are optimistic. A stratum's interval is computed "
        "per document.</p>\n",
    )


def _strata(p: SegmentationTriagePayload, lang: str) -> str:
    head = [
        localized(lang, "Strate", "Stratum"),
        localized(lang, "Pages", "Pages"),
        *(_label(k, lang) for k in _LABELS),
        localized(lang, "Documents", "Documents"),
        localized(lang, "Coût médian (pts)", "Median cost (pts)"),
        localized(lang, "Coût (pts) [IC]", "Cost (pts) [CI]"),
    ]
    rows = []
    for s in p.strata:
        pages = s.keep + s.resegment + s.undetermined + s.unmeasured
        interval = (
            f" [{_pts(s.ci_low, lang)} ; {_pts(s.ci_high, lang)}]"
            if s.cost is not None
            else ""
        )
        rows.append([
            escape(s.stratum) if s.stratum else localized(lang, "(sans)", "(none)"),
            _int(pages),
            *(
                f"{_int(n)} ({_share(n, pages, lang)})"
                for n in (s.keep, s.resegment, s.undetermined, s.unmeasured)
            ),
            _int(s.clusters),
            _pts(s.median_cost, lang),
            _pts(s.cost, lang) + interval,
        ])  # fmt: skip
    return _table(head, rows)


def _histogram(pages: Sequence[PageTriage], lang: str) -> str:
    """Un point de CER par barre ; au-delà de ``MAX_BINS`` barres, les extrêmes se
    rangent dans la dernière."""
    costs = [p.cost * 100 for p in pages if p.cost is not None]
    if not costs:
        return ""
    low = math.floor(min(costs))
    bins = min(MAX_BINS, math.floor(max(costs)) - low + 1)
    counts = [0] * bins
    for cost in costs:
        counts[min(bins - 1, math.floor(cost) - low)] += 1
    upper = low + bins
    caption = localized(
        lang,
        f"Coût des pages mesurées, de {low} à {upper} points (une barre par point ; "
        f"{len(costs)} pages).",
        f"Cost of measured pages, from {low} to {upper} points (one bar per point; "
        f"{len(costs)} pages).",
    )
    plot = bar_series([float(c) for c in counts], accent="#3a6ea5")
    return (
        f'<figure class="seg-hist">{plot}'
        f'<figcaption class="muted">{caption}</figcaption></figure>\n'
    )


def _top(pages: Sequence[PageTriage], lang: str) -> str:
    measured = sorted(
        (p for p in pages if p.cost is not None),
        key=lambda p: (-(p.cost or 0.0), p.document_id),
    )[:TOP_PAGES]
    if not measured:
        return ""
    head = [
        localized(lang, "Page", "Page"),
        localized(lang, "Strate", "Stratum"),
        localized(lang, "Coût (pts)", "Cost (pts)"),
        localized(lang, "Bornes", "Bounds"),
        localized(lang, "Étiquette", "Label"),
    ]
    rows = [
        [
            f"<code>{escape(p.document_id)}</code>",
            escape(p.stratum) if p.stratum else "—",
            _pts(p.cost, lang),
            f"[{_pts(p.low, lang)} ; {_pts(p.high, lang)}]",
            _label(p.label, lang),
        ]
        for p in measured
    ]
    title = localized(
        lang,
        f"<h3>Les {len(rows)} pages les plus coûteuses</h3>\n",
        f"<h3>The {len(rows)} costliest pages</h3>\n",
    )
    return title + _table(head, rows)


def _cer(rows: Sequence[RegionAttribution]) -> float | None:
    chars = sum(r.chars for r in rows)
    if chars == 0 or any(r.errors is None for r in rows):
        return None
    return sum(r.errors or 0 for r in rows) / chars


def _errors_by_pipeline(p: RegionAttributionPayload, lang: str) -> str:
    by_pipeline: dict[str, list[RegionAttribution]] = {}
    for row in p.rows:
        by_pipeline.setdefault(row.pipeline, []).append(row)
    head = [
        localized(lang, "Chaîne", "Chain"),
        localized(lang, "Régions", "Regions"),
        localized(lang, "Lignes VT", "GT lines"),
        *(localized(lang, f"Lignes {fr}", f"{en.capitalize()} lines")
          for _, fr, en in _ERRORS),
        localized(lang, "CER des régions (pts)", "Region CER (pts)"),
    ]  # fmt: skip
    rows = []
    for pipeline in sorted(by_pipeline):
        regions = [r for r in by_pipeline[pipeline] if r.region_id is not None]
        lines = sum(r.lines for r in regions)
        rows.append([
            f"<code>{escape(pipeline)}</code>",
            _int(len(regions)),
            _int(lines),
            *(
                f"{_int(n)} ({_share(n, lines, lang)})"
                for n in (sum(getattr(r, a) for r in regions) for a, _, _ in _ERRORS)
            ),
            _pts(_cer(by_pipeline[pipeline]), lang),
        ])  # fmt: skip
    return _table(head, rows)


def _key(row: RegionAttribution) -> tuple[str, int, str | None]:
    """La région de la VT d'une ligne d'attribution, toutes chaînes confondues."""
    return row.document_id, row.page, row.region_id


def _cost_by_error(
    p: RegionAttributionPayload, rule: SegmentationTriagePayload, lang: str
) -> str:
    """Sur les régions où la chaîne gardée commet chaque type d'erreur : CER de la
    chaîne gardée, de l'idéale, et leur écart, sur les mêmes caractères."""
    ideal = {_key(r): r for r in p.rows if r.pipeline == rule.ideal and r.region_id}
    kept = [
        r for r in p.rows
        if r.pipeline == rule.kept and r.region_id and _key(r) in ideal
    ]  # fmt: skip
    if not kept:
        return ""
    groups = [
        (localized(lang, fr, en), [r for r in kept if getattr(r, attr)])
        for attr, fr, en in _ERRORS
    ]
    clean = [r for r in kept if not any(getattr(r, a) for a, _, _ in _ERRORS)]
    groups.append((localized(lang, "aucune", "none"), clean))
    head = [
        localized(lang, "Erreur de la chaîne gardée", "Error of the kept chain"),
        localized(lang, "Régions", "Regions"),
        localized(lang, "Caractères VT", "GT characters"),
        f"CER <code>{escape(rule.kept)}</code> (pts)",
        f"CER <code>{escape(rule.ideal)}</code> (pts)",
        localized(lang, "Coût (pts)", "Cost (pts)"),
    ]
    rows = []
    for name, regions in groups:
        twins = [ideal[_key(r)] for r in regions]
        cer_k, cer_v = _cer(regions), _cer(twins)
        cost = None if cer_k is None or cer_v is None else cer_k - cer_v
        rows.append([
            name, _int(len(regions)), _int(sum(r.chars for r in regions)),
            _pts(cer_k, lang), _pts(cer_v, lang), _pts(cost, lang),
        ])  # fmt: skip
    note = localized(
        lang,
        '<p class="muted">Une région qui commet plusieurs types d\'erreur compte '
        "dans chacun.</p>\n",
        '<p class="muted">A region with several error types counts in each.</p>\n',
    )
    return _table(head, rows) + note


def _region_types(p: RegionTypesPayload, lang: str) -> str:
    head = [
        localized(lang, "Chaîne", "Chain"),
        localized(lang, "Type de région", "Region type"),
        localized(lang, "Régions", "Regions"),
        localized(lang, "Non couvertes", "Uncovered"),
        localized(lang, "Caractères non couverts", "Uncovered characters"),
    ]
    rows = [
        [
            f"<code>{escape(r.pipeline)}</code>",
            escape(r.region_type),
            _int(r.regions),
            f"{_int(r.uncovered)} ({_share(r.uncovered, r.regions, lang)})",
            f"{_int(r.uncovered_chars)} ({_share(r.uncovered_chars, r.chars, lang)})",
        ]
        for r in p.rows
    ]
    return _table(head, rows)


#: Couleur de chaque calque : VT, segmentation gardée (Gallica), resegmentation.
_STROKES = {"truth": "#4a7c59", "kept": "#a63a4f", "resegmented": "#3a6ea5"}
_ROLES = {
    "truth": ("vérité terrain", "ground truth"),
    "kept": ("segmentation gardée", "kept segmentation"),
    "resegmented": ("resegmentation", "resegmentation"),
}


def _path(layer: OverlayLayer) -> str:
    d = "".join(
        f"M{x0} {y0}h{x1 - x0}v{y1 - y0}h{x0 - x1}z" for x0, y0, x1, y1 in layer.boxes
    )
    return (
        f'<path d="{d}" fill="none" stroke="{_STROKES[layer.role]}" '
        'stroke-width="2" vector-effect="non-scaling-stroke"/>'
    )


def _overlay(page: PageOverlay, image: str | None, lang: str) -> str:
    height = max((layer.height for layer in page.layers), default=1000)
    background = (
        f'<image href="{escape(image)}" width="1000" height="{height}" '
        'preserveAspectRatio="none"/>'
        if image
        else ""
    )
    paths = "".join(_path(layer) for layer in page.layers)
    legend = " · ".join(
        f'<span style="color:{_STROKES[layer.role]}">■</span> '
        f"{localized(lang, *_ROLES[layer.role])} (<code>{escape(layer.name)}</code>)"
        + (localized(lang, ", tronqué", ", truncated") if layer.truncated else "")
        for layer in page.layers
    )
    return (
        '<figure class="seg-overlay">'
        f'<svg viewBox="0 0 1000 {height}" role="img" '
        f'aria-label="{escape(page.document_id)}">{background}{paths}</svg>'
        f"<figcaption><code>{escape(page.document_id)}</code> — "
        f"{_pts(page.cost, lang)} pts, {_label(page.label, lang)}<br>"
        f'<span class="muted">{legend}</span></figcaption></figure>\n'
    )


class SegmentationSection:
    """Le contrôle qualité de la segmentation : tri, erreurs, régions manquées."""

    name = "segmentation"
    requires: tuple[str, ...] = ()

    def render(self, result: RunResult, ctx: SectionContext) -> Html | None:
        lang = ctx.lang
        triage = next(
            (
                a.payload
                for a in result.analyses
                if isinstance(a.payload, SegmentationTriagePayload)
            ),
            None,
        )
        attribution = next(
            (
                a.payload
                for a in result.analyses
                if isinstance(a.payload, RegionAttributionPayload)
            ),
            None,
        )
        overlays = next(
            (
                a.payload
                for a in result.analyses
                if isinstance(a.payload, SegmentationOverlaysPayload)
            ),
            None,
        )
        types = next(
            (
                a.payload
                for a in result.analyses
                if isinstance(a.payload, RegionTypesPayload)
            ),
            None,
        )
        views = layout_views(result)
        if triage is None and attribution is None and types is None and views is None:
            return None
        parts = [
            localized(
                lang,
                "<h2>Segmentation (contrôle qualité)</h2>\n",
                "<h2>Segmentation (quality control)</h2>\n",
            )
        ]
        if triage is not None:
            parts += [
                localized(lang, "<h3>Tri des pages</h3>\n", "<h3>Page triage</h3>\n"),
                _rule(triage, lang),
                _strata(triage, lang),
                _histogram(triage.pages, lang),
                _top(triage.pages, lang),
            ]
        if overlays is not None and overlays.pages:
            parts += [
                localized(
                    lang,
                    "<h3>Superpositions des pages les plus coûteuses</h3>\n",
                    "<h3>Overlays of the costliest pages</h3>\n",
                ),
                "".join(
                    _overlay(page, ctx.images.get(page.document_id), lang)
                    for page in overlays.pages
                ),
            ]
        if attribution is not None:
            parts += [
                localized(
                    lang,
                    "<h3>Erreurs de segmentation, par chaîne</h3>\n",
                    "<h3>Segmentation errors, by chain</h3>\n",
                ),
                _errors_by_pipeline(attribution, lang),
            ]
            if triage is not None:
                parts += [
                    localized(
                        lang,
                        "<h3>Coût de chaque type d'erreur</h3>\n",
                        "<h3>Cost of each error type</h3>\n",
                    ),
                    _cost_by_error(attribution, triage, lang),
                ]
        if types is not None:
            parts += [
                localized(
                    lang,
                    "<h3>Régions de la vérité terrain manquées, par type</h3>\n",
                    "<h3>Missed ground-truth regions, by type</h3>\n",
                ),
                _region_types(types, lang),
            ]
        if views is not None and views.types:
            parts += [
                localized(
                    lang,
                    "<h3>Typologie des zones appariées</h3>\n",
                    "<h3>Types of the matched regions</h3>\n",
                ),
                type_agreement(views, lang),
            ]
        return Html("".join(parts))


__all__ = ["SegmentationSection"]
