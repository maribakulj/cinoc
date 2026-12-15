"""Commande ``cinoc corpus reference`` : désigner la sortie d'une chaîne comme
référence de comparaison (D-438).

Transport mince de :func:`cinoc.app.ocr_reference.designate_reference` : le run est
relu à son cache (aucun moteur), et le YAML du corpus écrit **à côté de la spec** (un
run refuse les images hors du dossier de sa spec), ses textes dans le dossier voisin
de même nom.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from cinoc.app.loader import dump_corpus_spec, load_run_spec
from cinoc.app.modules import (
    ModuleRegistry,
    discover_plugins,
    register_default_modules,
)
from cinoc.app.ocr_reference import OcrReferenceError, designate_reference
from cinoc.app.versioning import resolve_code_version


def add_reference_parser(
    verbes: argparse._SubParsersAction[argparse.ArgumentParser],  # noqa: SLF001
) -> None:
    """``cinoc corpus reference SPEC --pipeline NOM`` : sa surface."""
    cmd = verbes.add_parser(
        "reference",
        help="Prend la sortie d'une chaîne déjà exécutée comme référence de "
        "comparaison — un écart entre deux lectures, jamais une vérité terrain.",
    )
    cmd.add_argument("spec", help="Spec YAML du run.")
    cmd.add_argument("--pipeline", required=True, help="La chaîne à désigner.")
    cmd.add_argument(
        "--resume-dir", required=True, help="Cache du run (cinoc run --resume-dir)."
    )
    cmd.add_argument(
        "--output",
        default=None,
        help="YAML du corpus, dans le dossier de la spec (défaut : "
        "<spec>.reference.yaml) ; les textes vont dans le dossier voisin de même nom.",
    )
    cmd.add_argument(
        "--repetition",
        type=int,
        default=0,
        help="Répétition à relire (cinoc run --repeat) ; la première est 0.",
    )


def run_corpus_reference(args: argparse.Namespace) -> int:
    """Écrit les textes de référence et le YAML du corpus, et dit ce que c'est."""
    spec_path = Path(args.spec)
    output = Path(args.output or spec_path.with_suffix(".reference.yaml"))
    if output.parent.resolve() != spec_path.parent.resolve():
        raise OcrReferenceError(
            f"{output} n'est pas dans le dossier de la spec ({spec_path.parent}) : un "
            "run lit ses images sous le dossier de sa spec, celui-ci serait refusé."
        )
    dest = output.with_suffix("")
    if output.exists() or dest.exists():
        raise OcrReferenceError(
            f"{output} ou son dossier de textes existe déjà : choisissez un autre nom."
        )
    registry = ModuleRegistry()
    register_default_modules(registry)
    discover_plugins(registry, enabled=True)  # CLI local : code de confiance
    made = designate_reference(
        load_run_spec(spec_path),
        args.pipeline,
        dest,
        resume_dir=Path(args.resume_dir),
        registry=registry,
        code_version=resolve_code_version(),
        repetition=args.repetition,
        paths_root=spec_path.parent,
    )
    written = dump_corpus_spec(made.corpus, output)
    total = len(made.corpus.documents)
    print(
        f"{total - len(made.without_reference)} document(s) sur {total} avec la "
        f"référence OCR « {args.pipeline} » — corpus écrit : {written}"
    )
    if made.without_reference:
        print(
            f"Sans référence (unité en échec ou sortie coupée) : "
            f"{', '.join(made.without_reference)}"
        )
    print(
        "Ce n'est pas une vérité terrain : les chiffres seront un écart à cette "
        "lecture, pas une erreur."
    )
    return 0
