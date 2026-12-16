"""Les pages « Runs » et « Comparaison » (couche 8) : la liste des runs servis,
résumés par ce que chacun publie, et deux d'entre eux côte à côte — sans script.

Transport mince : le résumé vient de ``cinoc.app.run_query.run_overview`` (celle
de ``cinoc query``), l'écart de ``cinoc.reports.compare`` (celle de ``cinoc
compare`` et de l'outil MCP ``compare``). Rien n'est ré-agrégé ici, et aucun run
n'est dit meilleur qu'un autre : la liste donne l'étendue des CER publiés, la
comparaison nomme d'abord ce qui empêche de lire un écart.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from cinoc.app.results import RunResultError, load_run_result
from cinoc.app.run_query import RunOverview, run_overview
from cinoc.app.security import PathSecurityError
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.run_comparability import comparability
from cinoc.interfaces.web.catalog import available_reports, resolve_report
from cinoc.interfaces.web.i18n import strings_for
from cinoc.reports._numbers import fmt, fmt_pct
from cinoc.reports.compare import MetricDelta, comparability_text, compare_runs
from cinoc.reports.composition_diff import paired_differences

#: Les runs lancés de la page portent un identifiant tiré au hasard
#: (``web-<12 hex>``) : il ne dit rien à qui lit la liste, son corpus si.
_GENERATED = "web-"
#: Les mesures que le premier tableau de la comparaison montre ; toutes les
#: autres sont dans le second.
_HEADLINE = ("cer", "wer")


@dataclass(frozen=True)
class RunSummary:
    """Ce que la liste dit d'un run. ``problem`` : le fichier ne se relit pas,
    et pourquoi — il reste listé, sinon il disparaîtrait sans un mot."""

    name: str
    title: str
    corpus: str = ""
    n_documents: int = 0
    pipelines: tuple[str, ...] = ()
    #: Le plus bas et le plus haut CER publié, dans la première vue qui en a un.
    cer: tuple[float, float] | None = None
    #: (chaîne, pages notées, pages attendues) quand il en manque.
    partial: tuple[tuple[str, int, int], ...] = ()
    #: Les vues déclarées dont aucune mesure n'a de valeur.
    unmeasured: tuple[str, ...] = ()
    completed_at: datetime | None = None
    problem: str | None = None

    def matches(self, query: str) -> bool:
        """Chaque mot cherché se trouve dans le nom, le corpus ou une chaîne."""
        text = " ".join(
            (self.name, self.title, self.corpus, *self.pipelines)
        ).casefold()
        return all(word in text for word in query.casefold().split())


class RunSummaries:
    """Les résumés des runs d'un dossier, gardés tant que leur fichier ne change
    pas : la liste n'a pas à revalider des mégaoctets de JSON à chaque visite."""

    def __init__(self, reports_dir: Path) -> None:
        self._dir = reports_dir
        self._seen: dict[str, tuple[tuple[int, int], RunSummary]] = {}

    def all(self) -> list[RunSummary]:
        """Du plus récent au plus ancien ; les illisibles à la fin."""
        names = available_reports(self._dir)
        seen: dict[str, tuple[tuple[int, int], RunSummary]] = {}
        for name in names:
            stat = (self._dir / f"{name}.json").stat()
            key = (stat.st_size, stat.st_mtime_ns)
            known = self._seen.get(name)
            seen[name] = (
                known
                if known is not None and known[0] == key
                else (key, self._read(name))
            )
        # Remplacé d'un coup : un run retiré du dossier quitte la mémoire, et une
        # requête concurrente voit l'ancienne table ou la nouvelle, jamais un mélange.
        self._seen = seen
        rows = [seen[name][1] for name in names]
        rows.sort(
            key=lambda r: r.completed_at.timestamp() if r.completed_at else 0.0,
            reverse=True,
        )
        return rows

    def _read(self, name: str) -> RunSummary:
        try:
            result = load_run_result(self._dir / f"{name}.json")
        except RunResultError as exc:
            return RunSummary(name=name, title=name, problem=str(exc))
        return summarize(name, result)


def summarize(name: str, result: RunResult) -> RunSummary:
    """Le résumé d'un run, lu dans les agrégats qu'il publie."""
    seen = run_overview(result)
    view = _main_view(seen)
    cers = [a for a in seen.aggregates if a.view == view and a.metric == "cer"]
    values = [a.value for a in cers if a.value is not None]
    measured = {a.view for a in seen.aggregates if a.value is not None}
    return RunSummary(
        name=name,
        title=run_title(name, seen.corpus),
        corpus=seen.corpus,
        n_documents=seen.n_documents,
        pipelines=tuple(
            dict.fromkeys(entry.pipeline for entry in result.pipelines)
        ),
        cer=(min(values), max(values)) if values else None,
        partial=tuple(
            (a.pipeline, a.support, a.expected)
            for a in cers
            if a.support is not None
            and a.expected is not None
            and a.support < a.expected
        ),
        unmeasured=tuple(
            v for v in dict.fromkeys(a.view for a in seen.aggregates)
            if v not in measured
        ),
        completed_at=result.manifest.completed_at,
    )


def run_title(name: str, corpus: str) -> str:
    """Le nom sous lequel un run se lit : le sien, ou son corpus quand le sien a
    été tiré au hasard."""
    return corpus if name.startswith(_GENERATED) and corpus else name


def _main_view(seen: RunOverview) -> str | None:
    """La première vue, dans l'ordre du run, qui publie un CER."""
    return next((a.view for a in seen.aggregates if a.metric == "cer"), None)


def runs_page_context(
    summaries: Sequence[RunSummary],
    query: str,
    lang: str,
    links: Callable[[str], dict[str, str | None]],
) -> dict[str, object]:
    """Le contexte de ``home.html`` : les runs que ``query`` retient. ``links``
    donne les liens facultatifs d'un run (erreurs, ALTO), ``None`` si absents."""
    t = strings_for(lang)
    rows = [
        {
            "name": s.name,
            "title": s.title,
            "corpus": s.corpus,
            "n_documents": s.n_documents,
            "pipelines": s.pipelines,
            "cer": _range(s.cer, lang),
            "notes": _notes(s, t),
            "problem": s.problem,
            "date": (
                s.completed_at.strftime("%Y-%m-%d %H:%M") if s.completed_at else "—"
            ),
            "href": f"/reports/{quote(s.name, safe='')}/summary?lang={lang}",
            "zip_href": f"/reports/{quote(s.name, safe='')}/bundle.zip",
            **links(s.name),
        }
        for s in summaries
        if s.matches(query)
    ]
    return {"runs": rows, "n_runs": len(summaries), "query": query}


def _range(cer: tuple[float, float] | None, lang: str) -> str:
    if cer is None:
        return "—"
    low, high = (fmt_pct(v, lang) for v in cer)
    return low if low == high else f"{low} – {high}"


def _notes(summary: RunSummary, t: dict[str, str]) -> list[str]:
    """Ce qui manque à un run terminé : des pages non notées, une vue vide."""
    return [
        t["runs_partial"].format(pipeline=pipeline, done=done, total=total)
        for pipeline, done, total in summary.partial
    ] + [t["runs_unmeasured"].format(view=view) for view in summary.unmeasured]


def comparison_context(
    reports_dir: Path, names: Sequence[str], lang: str
) -> dict[str, object]:
    """Le contexte de ``compare.html`` pour deux runs de la liste, le plus ancien
    à gauche (A). Un autre nombre de runs, ou un run illisible, se dit."""
    t = strings_for(lang)
    context: dict[str, object] = {"problem": None, "sides": []}
    if len(names) != 2 or names[0] == names[1]:
        return {**context, "problem": t["compare_pick_two"]}
    try:
        loaded = [
            (name, load_run_result(resolve_report(reports_dir, name)))
            for name in names
        ]
    except RunResultError as exc:
        return {**context, "problem": str(exc)}
    except PathSecurityError:
        return {**context, "problem": t["compare_unknown"]}
    loaded.sort(key=lambda pair: pair[1].manifest.started_at)
    (name_a, a), (name_b, b) = loaded
    deltas = compare_runs(a, b)
    view = _main_view(run_overview(a))
    headline = [
        d
        for metric in _HEADLINE
        for d in deltas
        if d.view == view and d.metric == metric and d.delta is not None
    ]
    return {
        "problem": None,
        "sides": [_side(label, n, r, lang)
                  for label, n, r in (("A", name_a, a), ("B", name_b, b))],
        # Ces phrases sont déjà échappées par ``comparability_text``.
        "issues": [comparability_text(i, lang) for i in comparability(a, b)],
        "compositions": paired_differences(a.manifest, b.manifest),
        "view": view,
        "headline": [_row(d, lang, percent=True) for d in headline],
        "deltas": [_row(d, lang, percent=False) for d in deltas],
    }


def _side(label: str, name: str, result: RunResult, lang: str) -> dict[str, str]:
    manifest = result.manifest
    return {
        "label": label,
        "title": run_title(name, manifest.corpus_name),
        "corpus": manifest.corpus_name,
        "date": manifest.started_at.strftime("%Y-%m-%d %H:%M"),
        "href": f"/reports/{quote(name, safe='')}/summary?lang={lang}",
    }


def _row(delta: MetricDelta, lang: str, *, percent: bool) -> dict[str, str]:
    """Une ligne de comparaison ; ``percent`` : un taux d'erreur, son écart en
    points — sinon la valeur telle que le run la publie."""

    def shown(value: float | None) -> str:
        if value is None:
            return "—"
        return fmt_pct(value, lang, decimals=2) if percent else fmt(value, lang, ".4f")

    gap = "—"
    if delta.delta is not None:
        gap = (
            fmt(100 * delta.delta, lang, "+.2f")
            if percent
            else fmt(delta.delta, lang, "+.4f")
        )
    return {
        "pipeline": delta.pipeline,
        "view": delta.view,
        "metric": delta.metric,
        "a": shown(delta.value_a),
        "b": shown(delta.value_b),
        "delta": gap.replace("-", "−"),
        "support_a": _support(delta.support_a, delta.expected_a),
        "support_b": _support(delta.support_b, delta.expected_b),
    }


def _support(done: int | None, expected: int | None) -> str:
    return "—" if done is None else f"{done}/{done if expected is None else expected}"


__all__ = [
    "RunSummaries",
    "RunSummary",
    "comparison_context",
    "run_title",
    "runs_page_context",
    "summarize",
]
