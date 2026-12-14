"""Commande ``cinoc query`` : interroger un run déjà fait (couche 8).

Transport mince de ``cinoc.app.run_query`` — la même fonction que la route web
``/api/reports/{name}/query`` et que l'outil MCP ``query`` (D-405). Rien ici ne
calcule : la commande lit un ``RunResult``, appelle la couche ``app`` et affiche.

Trois formes, selon ce qu'on demande :

* sans filtre : ce que le run contient et ses agrégats principaux ;
* ``--document`` : tout ce que le run publie sur un document ;
* sinon : les observations filtrées, triées si ``--order`` l'est, par pages.

``--json`` rend la réponse telle que l'agent et le web la reçoivent.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import TYPE_CHECKING

from pydantic import BaseModel

from cinoc.app.results import load_run_result
from cinoc.app.run_inference import InferenceQuery, InferenceReport, run_inference
from cinoc.app.run_query import (
    MAX_LIMIT,
    DocumentDetail,
    ObservationPage,
    ObservationQuery,
    RunOverview,
    answer,
)

if TYPE_CHECKING:  # pragma: no cover
    _SousCommandes = argparse._SubParsersAction[argparse.ArgumentParser]  # noqa: SLF001


def add_query_parser(subparsers: _SousCommandes) -> None:
    """``cinoc query RESULT [filtres]`` : sa surface."""
    cmd = subparsers.add_parser(
        "query",
        help="Interroge un RunResult : agrégats, observations filtrées et triées, "
        "détail d'un document.",
    )
    cmd.add_argument("result", help="RunResult (JSON) à interroger.")
    cmd.add_argument("--document", default=None, help="Tout sur ce document.")
    cmd.add_argument("--view", default=None, help="Vue d'évaluation.")
    cmd.add_argument("--metric", default=None, help="Métrique (exigée pour trier).")
    cmd.add_argument(
        "--pipeline", action="append", default=[], help="Pipeline (répétable)."
    )
    cmd.add_argument("--stratum", default=None, help="Strate déclarée du corpus.")
    cmd.add_argument("--order", choices=("asc", "desc"), default=None)
    cmd.add_argument(
        "--limit",
        type=_bounded(1, MAX_LIMIT),
        default=50,
        help=f"Lignes par page (1 à {MAX_LIMIT}).",
    )
    cmd.add_argument(
        "--offset", type=_bounded(0, None), default=0, help="Où reprendre."
    )
    cmd.add_argument(
        "--inference",
        action="store_true",
        help="L'inférence que le run publie (tests appariés, rangs) pour --view, "
        "--metric et --pipeline : Δ, p, intervalle, statut — rien n'est recalculé.",
    )
    cmd.add_argument(
        "--json", action="store_true", help="Réponse en JSON, telle que MCP la rend."
    )
    cmd.set_defaults(handler=run_query)


def run_query(args: argparse.Namespace) -> int:
    """Exécute ``cinoc query`` ; ``CinocError`` (``RunQueryError`` comprise) si
    la question ne désigne rien — ``main`` la rapporte, code 1."""
    if args.inference:
        report = run_inference(
            load_run_result(args.result),
            InferenceQuery(
                view=args.view, metric=args.metric, pipelines=tuple(args.pipeline)
            ),
        )
        print(report.model_dump_json(indent=2) if args.json else _inference(report))
        return 0
    reply = answer(
        load_run_result(args.result),
        ObservationQuery(
            view=args.view,
            metric=args.metric,
            pipelines=tuple(args.pipeline),
            stratum=args.stratum,
            order=args.order,
            limit=args.limit,
            offset=args.offset,
        ),
        document=args.document,
    )
    if args.json:
        print(reply.model_dump_json(indent=2))
    else:
        print("\n".join(_lines(reply)))
    return 0


def _bounded(low: int, high: int | None) -> Callable[[str], int]:
    """Un entier dans ses bornes, refusé par ``argparse`` sinon (message, code 2)."""

    def parse(text: str) -> int:
        value = int(text)
        if value < low or (high is not None and value > high):
            borne = f"≥ {low}" if high is None else f"entre {low} et {high}"
            raise argparse.ArgumentTypeError(f"{text} : attendu {borne}")
        return value

    return parse


def _number(value: float | None) -> str:
    return "—" if value is None else f"{value:.4f}"


def _inference(report: InferenceReport) -> str:
    lines = [f"Run {report.run_id} — inférence publiée"]
    lines.append(
        "vue | métrique | estimande | paire | Δ | p | p Holm | IC | statut | n"
    )
    for r in report.paired:
        ic = f"[{_number(r.ci_low)} ; {_number(r.ci_high)}]"
        statut = r.status if r.reason is None else f"{r.status} ({r.reason})"
        lines.append(
            f"{r.view} | {r.metric} | {r.estimand} | {r.pair[0]} − {r.pair[1]} | "
            f"{_number(r.delta)} | {_number(r.p)} | {_number(r.p_holm)} | {ic} | "
            f"{statut} | {r.n_units} {r.unit}"
        )
    if report.ranks:
        lines.append("vue | métrique | test | pipelines | p | n documents")
    for test in report.ranks:
        p = _number(test.p) if test.reason is None else test.reason
        lines.append(
            f"{test.view} | {test.metric} | {test.test} | "
            f"{' ; '.join(test.pipelines)} | {p} | {test.n_documents}"
        )
    lines += [f"Vue {v} : aucune inférence publiée" for v in report.views_without]
    return "\n".join(lines)


def _lines(answer: BaseModel) -> list[str]:
    if isinstance(answer, RunOverview):
        lines = [
            f"Run {answer.run_id} — corpus {answer.corpus}, "
            f"{answer.n_documents} document(s), politique d'échec "
            f"{answer.failure_policy}"
        ]
        for view, metrics in answer.views.items():
            lines.append(f"Vue {view} : {', '.join(metrics)}")
        lines.append("pipeline | vue | métrique | valeur | n notés / attendus")
        lines += [
            f"{a.pipeline} | {a.view} | {a.metric} | {_number(a.value)} | "
            f"{a.support} / {a.expected}"
            for a in answer.aggregates
        ]
        lines += [
            f"Unités en échec — {p} : {n}"
            for p, n in sorted(answer.failed_units.items())
        ]
        return lines
    if isinstance(answer, ObservationPage):
        lines = ["document | pipeline | vue | métrique | valeur"]
        lines += [
            f"{r.document} | {r.pipeline} | {r.view} | {r.metric} | "
            f"{_number(r.value) if r.absent is None else r.absent}"
            for r in answer.rows
        ]
        suite = (
            ""
            if answer.next_offset is None
            else f" — suite : --offset {answer.next_offset}"
        )
        lines.append(f"{len(answer.rows)} sur {answer.total}{suite}")
        return lines
    assert isinstance(answer, DocumentDetail)
    lines = [
        f"Document {answer.document} (run {answer.run_id}), image {answer.image_ref}"
    ]
    for pipeline, unit in sorted(answer.outcomes.items()):
        motif = "" if unit.reason is None else f" ({unit.reason})"
        lines.append(f"{pipeline} : {unit.outcome}{motif}")
    lines += [
        f"  {r.pipeline} | {r.view} | {r.metric} | "
        f"{_number(r.value) if r.absent is None else r.absent}"
        for r in answer.observations
    ]
    return lines


__all__ = ["add_query_parser", "run_query"]
