"""Commande ``cinoc errors`` : construire et chercher l'index des erreurs d'un run
(couche 8).

Transport mince de ``cinoc.app.error_index`` — la même capacité que les outils
MCP ``errors_search`` et ``errors_group`` (D-406). Ses verbes :

* ``build`` re-note le run depuis son cache (aucun moteur), vérifie que chaque
  occurrence retombe sur la statistique publiée, et écrit
  ``<run>.errors.sqlite`` à côté du ``RunResult`` ;
* ``search`` lit cet index : occurrences filtrées, ou groupées
  (``--group-by confusion`` : les paires référence → sortie les plus
  fréquentes) ;
* ``rates`` donne la part de chaque type dans le taux de chaque chaîne, et ce taux
  recalculé sans les erreurs qu'on écarte (``--without-…``) ;
* ``judge`` pose un statut du carnet sur toute une sélection ;
* ``structure`` y lit les zones et les événements de lignes (D-427), filtrés ou
  groupés (``--group-by status`` : les statuts des zones, par côté).
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TYPE_CHECKING, get_args

from cinoc.adapters.storage.error_index_store import GroupBy, OccurrenceOrder
from cinoc.app.error_index import build_error_index
from cinoc.app.error_judgement import judge_selection
from cinoc.app.error_rates import RatesQuery, error_rates
from cinoc.app.error_search import (
    MAX_LIMIT,
    OccurrenceQuery,
    TypeShare,
    group_occurrences,
    occurrences_csv,
    search_occurrences,
)
from cinoc.app.error_types import NATURES
from cinoc.app.loader import load_run_spec
from cinoc.app.modules import (
    ModuleRegistry,
    discover_plugins,
    register_default_modules,
)
from cinoc.app.notebook import RUN_STATUSES
from cinoc.app.structure_search import (
    STRUCTURE_GROUPS,
    StructureQuery,
    group_structure,
    search_structure,
)
from cinoc.app.versioning import resolve_code_version

if TYPE_CHECKING:  # pragma: no cover
    _SousCommandes = argparse._SubParsersAction[argparse.ArgumentParser]  # noqa: SLF001

_KINDS = ("substitution", "deletion", "insertion", "mixed")


def add_errors_parser(subparsers: _SousCommandes) -> None:
    """``cinoc errors build|search|rates|judge|structure`` : leur surface."""
    cmd = subparsers.add_parser(
        "errors",
        help="Index des erreurs d'un run : chaque édition de texte, à sa place, "
        "cherchable et groupable.",
    )
    verbs = cmd.add_subparsers(dest="errors_command", required=True)
    build = verbs.add_parser(
        "build", help="Re-note le run depuis son cache et écrit son index."
    )
    build.add_argument("result", help="RunResult (JSON) du run.")
    build.add_argument("--spec", required=True, help="Spec YAML du run.")
    build.add_argument(
        "--resume-dir", required=True, help="Cache du run (cinoc run --resume-dir)."
    )
    search = verbs.add_parser("search", help="Cherche ou groupe les occurrences.")
    search.add_argument("result", help="RunResult (JSON) dont l'index est voisin.")
    _add_selection(search)
    search.add_argument(
        "--tolerated",
        action="store_true",
        help="Les différences que le profil de la vue replie (jamais comptées).",
    )
    search.add_argument("--group-by", choices=get_args(GroupBy))
    search.add_argument("--order", choices=get_args(OccurrenceOrder), default="text")
    search.add_argument("--limit", type=int, default=50, help=f"1 à {MAX_LIMIT}.")
    search.add_argument("--offset", type=int, default=0)
    search.add_argument("--json", action="store_true")
    search.add_argument(
        "--csv", default=None, metavar="FICHIER", help="Écrit toute la sélection."
    )
    _add_rates_parser(verbs)
    _add_judge_parser(verbs)
    _add_structure_parser(verbs)
    cmd.set_defaults(handler=run_errors)


def _add_selection(parser: argparse.ArgumentParser) -> None:
    """Les filtres d'une sélection d'occurrences : ce qu'on cherche, ou ce qu'on
    juge."""
    parser.add_argument("--view", default=None)
    parser.add_argument("--pipeline", action="append", default=[])
    parser.add_argument("--document", action="append", default=[])
    parser.add_argument("--kind", action="append", choices=_KINDS, default=[])
    parser.add_argument(
        "--type",
        action="append",
        default=[],
        dest="error_types",
        help="Type d'erreur (règles de error_types.yaml, ou other).",
    )
    parser.add_argument(
        "--nature",
        action="append",
        choices=NATURES,
        default=[],
        help="Convention d'écriture, défaut de la VT, ou erreur de lecture.",
    )
    parser.add_argument("--reference", default=None, help="Texte exact de la VT.")
    parser.add_argument("--hypothesis", default=None, help="Texte exact lu.")
    parser.add_argument("--truth-word", default=None, help="Mot entier de la VT.")
    parser.add_argument("--read-word", default=None, help="Mot entier lu.")
    parser.add_argument("--contains", default=None, help="Dans l'un ou l'autre.")
    parser.add_argument(
        "--same-as",
        action="append",
        default=[],
        metavar="PIPELINE",
        help="Ce que cette chaîne lit aussi, au même endroit : la VT est suspecte.",
    )
    parser.add_argument(
        "--unlike",
        action="append",
        default=[],
        metavar="PIPELINE",
        help="Ce que cette chaîne ne lit pas ainsi.",
    )
    parser.add_argument(
        "--confirmed-by",
        action="append",
        default=[],
        metavar="PIPELINE",
        help="Là où cette chaîne lit la VT : elle la confirme.",
    )
    parser.add_argument(
        "--attested",
        choices=("yes", "no"),
        default=None,
        help="Le mot lu existe, ou non, dans la VT du run.",
    )
    parser.add_argument(
        "--judged",
        action="append",
        choices=RUN_STATUSES,
        default=[],
        help="Ce qu'une personne a jugé ainsi au carnet.",
    )
    parser.add_argument(
        "--unjudged", action="store_true", help="Ce qui attend encore un avis."
    )


def _selection(args: argparse.Namespace) -> OccurrenceQuery:
    return OccurrenceQuery(
        view=args.view,
        pipelines=tuple(args.pipeline),
        documents=tuple(args.document),
        kinds=tuple(args.kind),
        error_types=tuple(args.error_types),
        natures=tuple(args.nature),
        reference=args.reference,
        hypothesis=args.hypothesis,
        contains=args.contains,
        same_as=tuple(args.same_as),
        unlike=tuple(args.unlike),
        confirmed_by=tuple(args.confirmed_by),
        truth_word=args.truth_word,
        read_word=args.read_word,
        attested=None if args.attested is None else args.attested == "yes",
        statuses=tuple(args.judged),
        unjudged=args.unjudged,
    )


def _add_rates_parser(verbs: _SousCommandes) -> None:
    rates = verbs.add_parser(
        "rates",
        help="Part de chaque type dans le taux d'erreur, et taux recalculé sans "
        "certaines erreurs.",
    )
    rates.add_argument("result", help="RunResult (JSON) dont l'index est voisin.")
    rates.add_argument("--view", default=None, help="Défaut : la première indexée.")
    rates.add_argument("--pipeline", action="append", default=[])
    rates.add_argument("--document", action="append", default=[])
    rates.add_argument("--without-type", action="append", default=[], metavar="TYPE")
    rates.add_argument(
        "--without-nature", action="append", choices=NATURES, default=[]
    )
    rates.add_argument(
        "--without-same-as",
        action="append",
        default=[],
        metavar="PIPELINE",
        help="Sans ce que cette autre chaîne lit aussi, au même endroit.",
    )
    rates.add_argument(
        "--without-status",
        action="append",
        choices=RUN_STATUSES,
        default=[],
        help="Sans ce qu'une personne a jugé ainsi au carnet.",
    )
    rates.add_argument("--json", action="store_true")


def _add_judge_parser(verbs: _SousCommandes) -> None:
    judge = verbs.add_parser(
        "judge", help="Pose un statut du carnet sur toutes les erreurs choisies."
    )
    judge.add_argument("result", help="RunResult (JSON) dont l'index est voisin.")
    judge.add_argument("--status", choices=RUN_STATUSES, required=True)
    judge.add_argument("--author", default="personne")
    judge.add_argument("--text", default="")
    _add_selection(judge)


def _add_structure_parser(verbs: _SousCommandes) -> None:
    structure = verbs.add_parser(
        "structure",
        help="Cherche ou groupe les zones (VT et sorties) ou les événements de "
        "lignes rangés dans l'index.",
    )
    structure.add_argument("result", help="RunResult (JSON) dont l'index est voisin.")
    structure.add_argument(
        "--lines", action="store_true", help="Les événements de lignes, pas les zones."
    )
    structure.add_argument("--view", default=None)
    structure.add_argument("--pipeline", action="append", default=[])
    structure.add_argument("--document", action="append", default=[])
    structure.add_argument("--side", choices=("truth", "output"), default=None)
    structure.add_argument("--status", action="append", default=[])
    structure.add_argument("--event", action="append", default=[])
    structure.add_argument("--truth-category", action="append", default=[])
    structure.add_argument("--output-category", action="append", default=[])
    structure.add_argument(
        "--group-by",
        choices=sorted({by for groups in STRUCTURE_GROUPS.values() for by in groups}),
    )
    structure.add_argument("--limit", type=int, default=50, help=f"1 à {MAX_LIMIT}.")
    structure.add_argument("--offset", type=int, default=0)
    structure.add_argument("--json", action="store_true")


def run_errors(args: argparse.Namespace) -> int:
    """Exécute ``cinoc errors`` ; une ``CinocError`` est rapportée par ``main``."""
    result_path = Path(args.result)
    if args.errors_command == "build":
        registry = ModuleRegistry()
        register_default_modules(registry)
        discover_plugins(registry, enabled=True)  # CLI local : code de confiance
        summary = build_error_index(
            result_path,
            load_run_spec(args.spec),
            resume_dir=Path(args.resume_dir),
            registry=registry,
            code_version=resolve_code_version(),
            paths_root=Path(args.spec).parent,
        )
        print(
            f"Index écrit : {summary.path} — {summary.units} unité(s), "
            f"{summary.occurrences} occurrence(s), empreinte {summary.fingerprint}"
        )
        return 0
    if args.errors_command == "structure":
        return _structure(result_path, args)
    if args.errors_command == "rates":
        return _rates(result_path, args)
    if args.errors_command == "judge":
        judged = judge_selection(
            result_path,
            _selection(args),
            status=args.status,
            author=args.author,
            text=args.text,
        )
        print(f"{judged} occurrence(s) jugée(s) « {args.status} » au carnet.")
        return 0
    query = _selection(args).model_copy(
        update={
            "tolerated": args.tolerated,
            "order": args.order,
            "limit": min(max(args.limit, 1), MAX_LIMIT),
            "offset": max(args.offset, 0),
        }
    )
    if args.csv is not None:
        Path(args.csv).write_text(occurrences_csv(result_path, query), encoding="utf-8")
        print(f"Sélection écrite : {args.csv}")
        return 0
    if args.group_by is not None:
        groups = group_occurrences(result_path, query, args.group_by)
        if args.json:
            print(groups.model_dump_json(indent=2))
            return 0
        metrics = ", ".join(groups.metrics)
        print(f"Run {groups.run_id} — {metrics}, groupes par {groups.by}")
        for g in groups.rows:
            key = " → ".join(repr(v) for v in g.key.values())
            print(f"{g.occurrences:6d} × {key} ({g.edits} édition(s))")
        print(f"{len(groups.rows)} sur {groups.total_groups} groupe(s)")
        print(_unclassified(groups.share))
        return 0
    page = search_occurrences(result_path, query)
    if args.json:
        print(page.model_dump_json(indent=2))
        return 0
    quoi = "différences tolérées (hors compte)" if page.tolerated else "occurrences"
    print(f"Run {page.run_id} — {quoi} : vue | pipeline | document:ligne | nature")
    for r in page.rows:
        ligne = "?" if r.line is None else r.line
        regle = "" if r.rule is None else f" ({r.rule})"
        print(
            f"{r.view} | {r.pipeline} | {r.document}:{ligne} | {r.kind}, "
            f"{r.error_type} : "
            f"…{r.before[-12:]}[{r.reference}→{r.hypothesis}]{r.after[:12]}…{regle}"
        )
    suite = (
        "" if page.next_offset is None else f" — suite : --offset {page.next_offset}"
    )
    print(f"{len(page.rows)} sur {page.total}{suite}")
    print(_unclassified(page.share))
    return 0


def _rates(result_path: Path, args: argparse.Namespace) -> int:
    page = error_rates(
        result_path,
        RatesQuery(
            view=args.view,
            pipelines=tuple(args.pipeline),
            documents=tuple(args.document),
            without_types=tuple(args.without_type),
            without_natures=tuple(args.without_nature),
            without_same_as=tuple(args.without_same_as),
            without_statuses=tuple(args.without_status),
        ),
    )
    if args.json:
        print(page.model_dump_json(indent=2))
        return 0
    print(f"Run {page.run_id} — vue {page.view}, {page.metric}")
    for p in page.pipelines:
        reduced = f" → {_percent(p.kept_rate)} sans" if page.reduced else ""
        print(
            f"{p.pipeline} : {_percent(p.rate)}{reduced} ; documents sans erreur : "
            f"{p.clean}{f' → {p.kept_clean}' if page.reduced else ''} "
            f"sur {p.documents}"
        )
        for t in p.types:
            gone = f", {t.dropped} écartée(s)" if t.dropped else ""
            print(
                f"  {_percent(t.share):>8}  {t.error_type} ({t.nature}) : "
                f"{t.occurrences} occurrence(s), {t.edits} édition(s){gone}"
            )
    if page.reduced:
        print(
            "Taux « sans » : mêmes alignement et dénominateur, éditions retirées ; "
            "une lecture exploratoire, pas un score publié."
        )
    return 0


def _percent(rate: float | None) -> str:
    if rate is None:
        return "—"
    return "< 0.01 %" if 0 < rate < 5e-5 else f"{100 * rate:.2f} %"


def _structure(result_path: Path, args: argparse.Namespace) -> int:
    query = StructureQuery(
        kind="lines" if args.lines else "zones",
        view=args.view,
        pipelines=tuple(args.pipeline),
        documents=tuple(args.document),
        side=args.side,
        statuses=tuple(args.status),
        events=tuple(args.event),
        truth_categories=tuple(args.truth_category),
        output_categories=tuple(args.output_category),
        limit=min(max(args.limit, 1), MAX_LIMIT),
        offset=max(args.offset, 0),
    )
    if args.group_by is not None:
        groups = group_structure(result_path, query, args.group_by)
        if args.json:
            print(groups.model_dump_json(indent=2))
            return 0
        print(f"Run {groups.run_id} — {groups.kind}, groupes par {groups.by}")
        for g in groups.rows:
            key = " · ".join("—" if v is None else str(v) for v in g.key.values())
            print(f"{g.count:6d} × {key}")
        print(f"{len(groups.rows)} sur {groups.total_groups} groupe(s)")
        return 0
    page = search_structure(result_path, query)
    if args.json:
        print(page.model_dump_json(indent=2))
        return 0
    if page.kind == "zones":
        print(f"Run {page.run_id} — zones : vue | pipeline | document:page | côté")
        for r in page.rows:
            pair = "—" if r["pair"] is None else r["pair"]
            print(
                f"{r['view']} | {r['pipeline']} | {r['document']}:{r['page']} | "
                f"{r['side']} {r['zone']} : {r['status']}, paire {pair}, "
                f"{r['truth_category'] or '—'} → {r['output_category'] or '—'}, "
                f"({r['x0']}, {r['y0']}, {r['x1']}, {r['y1']})"
            )
    else:
        print(f"Run {page.run_id} — lignes : vue | pipeline | document:page | côté")
        for r in page.rows:
            print(
                f"{r['view']} | {r['pipeline']} | {r['document']}:{r['page']} | "
                f"{r['side']} ligne {r['line']} : {r['event']} "
                f"({r['x0']}, {r['y0']}, {r['x1']}, {r['y1']})"
            )
    suite = (
        "" if page.next_offset is None else f" — suite : --offset {page.next_offset}"
    )
    print(f"{len(page.rows)} sur {page.total}{suite}")
    return 0


def _unclassified(share: TypeShare) -> str:
    """La part non classée de la sélection, toujours dite (E5)."""
    part = (
        f" ({share.unclassified / share.occurrences:.1%})" if share.occurrences else ""
    )
    return (
        f"Non classées (other) : {share.unclassified} sur {share.occurrences}{part}"
    )


__all__ = ["add_errors_parser", "run_errors"]
