"""Commande ``cinoc archive`` : sceller, vérifier, relire, reproduire, réévaluer,
réexécuter (couche 8).

Un seul groupe, **une** capacité — l'archive de ``cinoc.app.archive``
— que le web ne reproduit pas : une archive est un objet de fichiers (un dossier
BagIt qu'on publie, qu'on télécharge, dont on compare l'empreinte), pas une page.
Rien ici ne calcule : chaque verbe appelle ``Archive`` et affiche.

**Quatre opérations** sur une archive, quatre verbes : ``verify`` (intégrité, et
authenticité **si** une ancre est fournie), ``reproduce`` (même protocole, égalité
stricte des statistiques et agrégats), ``rescore`` (nouveau protocole, filiation),
``rerun`` (les moteurs rejoués : de nouvelles sorties, aucune identité promise pour
un moteur stochastique).

L'**empreinte racine** (le SHA-256 du ``tagmanifest``) est rendue par ``seal`` ; le
fichier ``<archive>.anchor`` n'en est qu'une **commodité** — altérable avec
l'archive. L'authenticité exige une ancre transmise par un canal indépendant (un
commit, une provenance publiée) et passée à ``--anchor``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from cinoc.app.archive import Archive
from cinoc.app.loader import load_run_spec
from cinoc.app.modules import (
    ModuleRegistry,
    discover_plugins,
    register_default_modules,
)
from cinoc.app.results import dump_run_result, load_run_result
from cinoc.domain.errors import CinocError

if TYPE_CHECKING:  # pragma: no cover
    _SousCommandes = argparse._SubParsersAction[argparse.ArgumentParser]  # noqa: SLF001


def add_archive_parser(subparsers: _SousCommandes) -> None:
    """``cinoc archive seal|verify|rescore|reproduce`` : leur surface."""
    archive_cmd = subparsers.add_parser(
        "archive",
        help="Scelle une campagne et la relit, la reproduit, la réévalue ou la "
        "réexécute.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Une archive BagIt scellée : quatre opérations distinctes, "
        "dont aucune n'écrit l'archive.",
        epilog="Les quatre opérations :\n"
        "  relecture (verify) : rien ne s'exécute, les octets sont ceux du run ;\n"
        "    intégrité, et authenticité seulement si --anchor est fournie.\n"
        "  reproduction métrologique (reproduce) : même protocole, égalité stricte\n"
        "    des statistiques et des agrégats, aucun moteur.\n"
        "  réévaluation (rescore) : nouveau protocole éventuel, filiation, aucun\n"
        "    moteur.\n"
        "  réexécution (rerun) : les moteurs rejoués, nouvelles sorties, aucune\n"
        "    identité promise pour un moteur stochastique.\n",
    )
    verbes = archive_cmd.add_subparsers(dest="archive_command", required=True)

    seal = verbes.add_parser(
        "seal", help="Scelle un cache et son résultat en un sac BagIt."
    )
    seal.add_argument("cache", help="Dossier du cache (--resume-dir) du run.")
    seal.add_argument("--spec", required=True, help="La spec du run (YAML).")
    seal.add_argument(
        "--result", required=True, help="Le RunResult du run (--json-output)."
    )
    seal.add_argument("-o", "--output", required=True, help="Dossier de l'archive.")
    seal.add_argument(
        "--hard-links",
        action="store_true",
        help="Lie les blobs du cache au sac par lien dur, au lieu de les copier "
        "(reflink si possible). À éviter : une écriture en place les altère tous.",
    )

    for name, aide in (
        (
            "verify",
            "Vérifie l'intégrité d'une archive ; l'authenticité seulement si --anchor.",
        ),
        (
            "reproduce",
            "Reproduit sous le même protocole : égalité stricte des statistiques.",
        ),
        (
            "rescore",
            "Réévalue sans moteur, éventuellement sous un nouveau protocole.",
        ),
        ("rerun", "Réexécute les moteurs : nouvelles sorties, nulle identité."),
    ):
        verbe = verbes.add_parser(name, help=aide)
        verbe.add_argument("archive", help="Dossier de l'archive.")
        verbe.add_argument(
            "--anchor",
            default=None,
            help="Empreinte racine reçue par un canal INDÉPENDANT (64 hexadécimaux) : "
            "comparée à celle de l'archive. Le fichier <archive>.anchor voisin n'en "
            "est pas un.",
        )
        verbe.add_argument(
            "--allow-links",
            action="store_true",
            help="Accepte les liens durs (archive scellée avec --hard-links).",
        )
        if name != "verify":
            verbe.add_argument(
                "-o", "--output", required=True, help="Où écrire le RunResult."
            )
        if name == "rescore":
            verbe.add_argument(
                "--spec",
                default=None,
                help="Une autre spec : ses vues remplacent l'évaluation de "
                "l'archive (réévaluation sous une nouvelle définition).",
            )


def _anchor(value: str | None) -> str | None:
    """L'ancre fournie : 64 hexadécimaux, reçus par un canal **indépendant**. Un
    **fichier** (le ``<archive>.anchor`` voisin, par exemple) n'en est pas un : il
    s'altère avec l'archive. Il est écarté, et le dit — le verdict reste « intégrité
    seulement »."""
    if value is None:
        return None
    if Path(value).is_file():
        print(
            f"Ancre ignorée : {value} est un fichier, pas une empreinte reçue par un "
            "canal indépendant (un fichier voisin de l'archive s'altère avec elle).",
            file=sys.stderr,
        )
        return None
    return value.strip().lower()


def _registry() -> ModuleRegistry:
    registry = ModuleRegistry()
    register_default_modules(registry)
    discover_plugins(registry, enabled=True)  # CLI local : code de confiance
    return registry


def run_archive(args: argparse.Namespace) -> int:
    """Exécute le verbe de ``cinoc archive`` choisi ; ``CinocError`` si l'archive
    est refusée (``main`` la rapporte, code de sortie 1)."""
    if args.archive_command == "seal":
        archive = Archive.seal(
            cache=Path(args.cache),
            spec=load_run_spec(args.spec),
            result=load_run_result(args.result),
            destination=Path(args.output),
            sharing="lien_dur" if args.hard_links else "auto",
        )
        print(f"Archive scellée : {args.output}")
        print(f"Empreinte racine : {archive.root_fingerprint}")
        print(
            f"({args.output}.anchor n'est qu'une commodité, altérable avec l'archive : "
            "publiez l'empreinte par un canal indépendant — commit, provenance — "
            "pour que l'authenticité puisse se vérifier.)"
        )
        return 0
    archive = Archive.open(
        Path(args.archive),
        anchor=_anchor(args.anchor),
        allow_links=args.allow_links,
    )
    if args.archive_command == "verify":
        print(f"Archive intègre : {args.archive}")
        print(f"Empreinte racine : {archive.root_fingerprint}")
        if archive.verdict.authenticity == "confirmed":
            print("Authenticité confirmée : l'empreinte racine égale l'ancre fournie.")
        else:
            print(
                "Conclusion : intégrité seulement — aucune ancre fournie, "
                "l'authenticité n'est pas vérifiée."
            )
        return 0
    if args.archive_command == "rescore":
        spec = (
            load_run_spec(args.spec, truths_must_exist=False) if args.spec else None
        )
        result = archive.rescore(spec=spec)
    elif args.archive_command == "reproduce":
        result = archive.reproduce()
    elif args.archive_command == "rerun":
        result = archive.rerun(registry=_registry())
    else:  # pragma: no cover (argparse borne les verbes)
        raise CinocError(f"verbe d'archive inconnu : {args.archive_command!r}")
    dump_run_result(result, args.output)
    print(f"Résultat écrit : {args.output}")
    print(f"Dérivé de l'archive d'empreinte racine {archive.root_fingerprint}")
    return 0


__all__ = ["add_archive_parser", "run_archive"]
