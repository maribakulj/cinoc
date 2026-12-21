"""La page « Synthèse » d'un run servi (couche 8, D-441) : ce qu'on cherche en
premier — les taux par chaîne avec leurs pages, les pages les plus fautives, cinq
questions à déplier — et ce que ce run ne montre pas, avec la raison.

Transport mince : les valeurs sont les agrégats publiés (``run_overview`` et les
mesures clés du rapport), les pages celles de ``app.run_pages``, les confusions
celles de l'index des erreurs, les analyses présentes celles que le rapport
remplit (``ReportRenderer.coverage``). Le rapport complet reste à côté, en entier ;
chaque question y renvoie. Aucune chaîne n'est dite meilleure qu'une autre :
l'ordre est celui du tri global que le rapport publie déjà (B7).
"""

from __future__ import annotations

import math
from collections import Counter
from pathlib import Path
from urllib.parse import quote, urlencode

from cinoc.app.error_index import ErrorIndexError, index_path_for
from cinoc.app.error_search import OccurrenceQuery, describe_index, group_occurrences
from cinoc.app.notebook import page_reviews
from cinoc.app.portable_paths import confine_image_refs
from cinoc.app.report_images import image_ref_for
from cinoc.app.results import RunResultError, load_run_result
from cinoc.app.run_pages import RunPages, run_pages
from cinoc.app.variance import read_variance
from cinoc.evaluation.result import MetricScore, RunResult
from cinoc.interfaces.web.i18n import strings_for
from cinoc.interfaces.web.routers._runs_page import run_title
from cinoc.reports._numbers import fmt, fmt_pct
from cinoc.reports.analysis_coverage import Absence, Analysis
from cinoc.reports.engine_badges import engine_order
from cinoc.reports.html import view_label
from cinoc.reports.metric_categories import higher_is_better, is_established
from cinoc.reports.renderer import default_report_renderer
from cinoc.reports.sections._profile_text import profile_definition
from cinoc.reports.sections._tables import (
    global_ranking,
    in_ranking_order,
    is_displayed,
    ordered_unique,
)
from cinoc.reports.sections.key_measures import (
    established_label,
    principal_hypotheses,
    seconds_per_page,
)

#: Mesures du premier tableau, à côté du taux d'erreur par page.
_COLUMNS = 3
#: Pages montrées en vignettes, pages du tableau, confusions.
_THUMBNAILS, _WORST, _CONFUSIONS = 4, 8, 10
#: Largeur utile de la bande de points, en pourcentage, et sa marge.
_SPAN, _MARGIN = 96.0, 2.0

#: Les raisons d'une absence, dans l'ordre de ce qu'on peut y faire.
_REASONS: tuple[Absence, ...] = ("fast", "undeclared", "empty")

#: À quelle question répond chaque section du rapport.
_QUESTIONS: dict[str, tuple[str, ...]] = {
    "errors": (
        "sign_inventory", "error_shares", "risk_profile", "word_errors", "taxonomy",
        "lines", "textual_fidelity", "philology",
        "structured_data", "ner", "structure", "segmentation", "conformity",
        "correction", "decisions", "diagnostics", "calibration",
    ),
    "pages": ("dispersion", "corpus_composition", "applicability"),
    "gap": ("paired_comparison", "cross_engine", "engine_duel"),
    "cost": ("economics",),
    "method": ("composition", "methodology"),
}


def summary_page_context(
    name: str, origin: Path, lang: str, *, view: str | None, image_root: Path | None
) -> dict[str, object]:
    """Le contexte de ``summary.html`` pour le run ``name``, dont le ``RunResult``
    d'origine est ``origin`` ; ``image_root`` : la racine de ses images."""
    base = f"/reports/{quote(name, safe='')}"
    context: dict[str, object] = {"run_title": name, "run_base": base, "problem": None}
    try:
        result = load_run_result(origin)
    except RunResultError as exc:
        return {**context, "problem": str(exc)}
    manifest = result.manifest
    listed = run_pages(result, {}, view=view, order="worst")
    views = ordered_unique(p.view for p in result.pipelines)
    chosen = view if view in views else listed.view or next(iter(views), None)
    if chosen != listed.view:
        # Une vue sans taux par page (mise en page) : ses mesures, sans points.
        listed = RunPages(listed.views, chosen, None, (), ())
    coverage = default_report_renderer().coverage(result, lang)

    def page_link(document: str) -> str:
        query = {"view": listed.view, "order": "worst", "lang": lang}
        return f"{base}/document/{quote(document, safe='')}?" + urlencode(
            {k: v for k, v in query.items() if v}
        )

    worst = [page for page in listed.pages if page.worst is not None][:_WORST]
    illustrated = _with_image(
        result, [page.document for page in worst[:_THUMBNAILS]], image_root
    )
    return {
        **context,
        "run_title": run_title(name, manifest.corpus_name),
        "corpus": manifest.corpus_name,
        "n_documents": manifest.n_documents,
        "date": manifest.completed_at.strftime("%Y-%m-%d %H:%M"),
        "views": {
            v: (view_label(v, lang), f"{base}/summary?"
                + urlencode({"view": v, "lang": lang}))
            for v in views
        },
        "view": chosen,
        "metric": listed.metric,
        "pages_href": f"{base}/pages?" + urlencode({"order": "worst", "lang": lang}),
        **_chains(result, listed, chosen, lang),
        "spread": _spread(origin, chosen, listed.metric, lang),
        "units": Counter(u.outcome for u in result.usage),
        "pending": sum(1 for r in page_reviews(origin).values() if r.pending),
        "worst": [
            {
                "document": page.document,
                "href": page_link(page.document),
                "image": f"{base}/image/{quote(page.document, safe='')}"
                if page.document in illustrated
                else None,
                "rate": fmt_pct(page.worst or 0.0, lang),
                "values": [
                    "—" if (v := page.values.get(p)) is None else fmt_pct(v, lang)
                    for p in listed.pipelines
                ],
            }
            for page in worst
        ],
        "n_thumbnails": _THUMBNAILS,
        "pipelines": listed.pipelines,
        "confusions": _confusions(base, origin, chosen, lang),
        "hypotheses": principal_hypotheses(
            result, chosen, engine_order(p.pipeline for p in result.pipelines), lang
        )
        if chosen is not None
        else "",
        "normalization": next(
            (
                profile_definition(v, lang)
                for v in manifest.view_specs
                if v.name == chosen and listed.metric is not None
            ),
            None,
        ),
        "code_version": manifest.code_version,
        "chains": [
            (spec.name, " → ".join(step.adapter_name for step in spec.steps))
            for spec in manifest.pipeline_specs
        ],
        "binaries": sorted(manifest.system_binaries_lock.items()),
        "sections": _sections(base, coverage, lang),
        "absent": _absent(coverage, lang),
        "n_analyses": len(coverage),
        "command": f"cinoc run <config.yaml> --resume-dir <cache> --offline "
        f"--analyses toutes --json {origin.name}",
    }


def _with_image(
    result: RunResult, documents: list[str], root: Path | None
) -> set[str]:
    """Ceux des ``documents`` dont l'image se lit, dans la racine du run : un
    corpus déplacé ne laisse pas de cadre vide."""
    confined = result if root is None else confine_image_refs(result, root)
    found = {d: image_ref_for(confined, d, image_root=root) for d in documents}
    return {d for d, path in found.items() if path and Path(path).is_file()}


def _chains(
    result: RunResult, listed: RunPages, view: str | None, lang: str
) -> dict[str, object]:
    """Une ligne par chaîne de la vue : ses agrégats, ses pages, sa durée."""
    pipes = [p for p in result.pipelines if p.view == view]
    if not pipes:
        return {"chain_rows": [], "columns": [], "ticks": []}
    ranking = global_ranking(result, pipes[0].view, listed.metric or "cer")
    scores = {
        p.pipeline: {s.metric: s for s in result.principal_aggregate(p)} for p in pipes
    }
    columns = _columns(scores, listed.metric)
    durations = seconds_per_page(result.usage)
    longest = max((d.all for d in durations.values()), default=0.0)
    top = _top([v for page in listed.pages for v in page.values.values() if v])
    rows = []
    for p in in_ranking_order(pipes, ranking):
        own = scores[p.pipeline]
        rates = [
            v for page in listed.pages if (v := page.values.get(p.pipeline)) is not None
        ]
        main = own.get(listed.metric or "")
        spent = durations.get(p.pipeline)
        rows.append(
            {
                "name": p.pipeline,
                "values": [
                    _shown(own.get(metric), lang, percent=listed.metric is not None)
                    for metric in columns
                ],
                "dots": _dots(rates, top),
                "mark": None
                if main is None or main.value is None
                else _at(main.value, top),
                "range": (fmt_pct(min(rates), lang), fmt_pct(max(rates), lang))
                if rates
                else None,
                "n_pages": len(rates),
                "support": None
                if main is None
                or main.support is None
                or main.expected is None
                or main.support >= main.expected
                else (main.support, main.expected),
                "seconds": None
                if spent is None
                else f"{fmt(spent.all, lang, '.1f')} s{' ↺' if spent.resumed else ''}",
                "cost_width": 0.0
                if spent is None or not longest
                else round(100 * spent.all / longest, 1),
            }
        )
    return {
        "chain_rows": rows,
        "columns": [
            (
                established_label(m) if is_established(m) else m.replace("_", " "),
                higher_is_better(m),
            )
            for m in columns
        ],
        "ticks": [(_at(top * i / 4, top), _tick(top * i / 4, lang)) for i in range(5)]
        if listed.metric
        else [],
        "resumed": any(d.resumed for d in durations.values()),
    }


def _spread(
    origin: Path, view: str | None, main: str | None, lang: str
) -> dict[str, object] | None:
    """Un run répété : par chaîne, la plus basse et la plus haute valeur de la mesure
    principale — de chaque mesure publiée, dans une vue qui n'a pas de taux par page
    (``app.variance``). ``None`` : un seul passage."""
    summary = read_variance(origin)
    if summary is None:
        return None
    return {
        "runs": summary.runs,
        "rows": [
            (
                s.pipeline,
                established_label(s.metric)
                if is_established(s.metric)
                else s.metric.replace("_", " "),
                fmt_pct(s.minimum, lang, decimals=2)
                if main
                else fmt(s.minimum, lang, ".3f"),
                fmt_pct(s.maximum, lang, decimals=2)
                if main
                else fmt(s.maximum, lang, ".3f"),
            )
            for s in summary.spreads
            if s.view == view
            and s.metric == (main or s.metric)
            and s.minimum is not None
            and s.maximum is not None
        ],
    }


def _columns(
    scores: dict[str, dict[str, MetricScore]], main: str | None
) -> list[str]:
    """Les mesures du tableau : le taux des pages d'abord, puis les établies ; à
    défaut (mise en page), les premières que la vue publie."""
    known = [
        metric
        for metric in ordered_unique(m for own in scores.values() for m in own)
        if is_displayed(metric)
        and any(
            (s := own.get(metric)) is not None and s.value is not None
            for own in scores.values()
        )
    ]
    first = [m for m in known if m == main]
    rest = [m for m in known if m != main]
    established = [m for m in rest if is_established(m)]
    return [*first, *(established if first or established else rest)][:_COLUMNS]


def _shown(score: MetricScore | None, lang: str, *, percent: bool) -> str:
    """Un taux en pourcentage ; une mesure de mise en page telle que publiée."""
    if score is None or score.value is None:
        return "—"
    if percent:
        return fmt_pct(score.value, lang, decimals=2)
    return fmt(score.value, lang, ".3f")


def _tick(value: float, lang: str) -> str:
    """Une graduation, sans décimale quand elle tombe juste."""
    points = round(value * 100, 2)
    return fmt_pct(value, lang, decimals=0 if points == int(points) else 1)


def _top(rates: list[float]) -> float:
    """Le haut de l'échelle : un quart rond au-dessus du pire taux."""
    worst = max(rates, default=0.0)
    if worst <= 0:
        return 0.04
    step = 10 ** math.floor(math.log10(worst / 4))
    return next(
        (top for k in (1, 2, 2.5, 5, 10) if (top := 4 * k * step) >= worst - 1e-12),
        worst,
    )


def _at(value: float, top: float) -> float:
    return round(_MARGIN + _SPAN * min(value / top, 1.0), 1)


def _dots(rates: list[float], top: float) -> list[tuple[float, float]]:
    """(position, opacité) : les pages au même endroit font un point plus noir —
    une bande reste légère, qu'elle résume neuf pages ou cinq mille."""
    seen = Counter(_at(rate, top) for rate in rates)
    return [(x, round(min(0.28 * n, 0.9), 2)) for x, n in sorted(seen.items())]


def _confusions(
    base: str, origin: Path, view: str | None, lang: str
) -> dict[str, object]:
    """Les confusions les plus fréquentes de la vue, toutes chaînes réunies ;
    sans index à jour, la raison et la commande qui le construit."""
    missing: dict[str, object] = {
        "rows": [],
        "problem": None,
        "command": f"cinoc errors build {origin.name} "
        "--spec <config.yaml> --resume-dir <cache>",
    }
    if not index_path_for(origin).is_file():
        return missing
    try:
        if view not in describe_index(origin).views:
            return {**missing, "command": None}
        groups = group_occurrences(
            origin, OccurrenceQuery(view=view, limit=_CONFUSIONS), "confusion"
        )
    except ErrorIndexError as exc:
        return {**missing, "problem": str(exc)}
    most = max((row.occurrences for row in groups.rows), default=1)
    return {
        **missing,
        "command": None,
        "rows": [
            {
                "reference": row.key["reference"],
                "hypothesis": row.key["hypothesis"],
                "n": row.occurrences,
                "width": round(100 * row.occurrences / most, 1),
                "href": f"{base}/errors?"
                + urlencode({"view": view or "", **row.key, "lang": lang}),
            }
            for row in groups.rows
        ],
    }


def _sections(
    base: str, coverage: tuple[Analysis, ...], lang: str
) -> dict[str, list[tuple[str, str]]]:
    """Par question, les sections que le rapport de ce run remplit."""
    present = {a.name: a.label for a in coverage if a.absent is None}
    return {
        question: [
            (present[name], f"{base}?lang={lang}#r-{name}")
            for name in names
            if name in present
        ]
        for question, names in _QUESTIONS.items()
    }


def _absent(coverage: tuple[Analysis, ...], lang: str) -> list[dict[str, object]]:
    """Les analyses absentes, par raison."""
    t = strings_for(lang)
    groups: list[dict[str, object]] = []
    for reason in _REASONS:
        labels = [a.label for a in coverage if a.absent == reason]
        if labels:
            groups.append(
                {
                    "reason": reason,
                    "title": t[f"summary_absent_{reason}"],
                    "hint": t[f"summary_absent_{reason}_hint"],
                    "labels": labels,
                }
            )
    return groups


__all__ = ["summary_page_context"]
