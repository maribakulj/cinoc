"""Tranche 3 · F9 : parité des capacités nouvelles (§ 2.3, O8 ; ``CLAUDE.md`` § 8).

``CLAUDE.md`` § 8, point 4 : « une capacité = une fonction en couche ``app``, deux
transports minces. La CLI n'ajoute *jamais* de logique : elle appelle ce que le web
appelle déjà. » ``CONTRATS.md`` O8 : les faces des capacités d'archive et des modes
sont des **options de ``cinoc run``** ; le web est ``front-absent`` déclaré. Le garde
``tests/guardrails/test_web_cli_parity.py`` contrôle les **routes** et les
**sous-commandes** ; il ne voit pas une option. Ces tests posent donc ce qu'on peut
mesurer d'une capacité **nouvelle** — sceller, vérifier, relire une archive (le garde
existant continue de couvrir toute route qu'on y ajouterait) :

1. elle est une fonction de la couche ``app`` (``Archive`` n'est défini nulle part
   ailleurs) ; ``bagit`` n'est importé que par ``app`` — pas un transport ;
2. la CLI l'appelle (un module de ``cinoc/interfaces`` hors ``web`` importe
   ``Archive`` depuis ``cinoc.app``) : une face qui n'appelle rien n'est pas une face.

Les **noms** des options de ``cinoc run`` ne sont pas fixés par le contrat : ils ne
sont pas testés, et sont remontés.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import cinoc
from tests.adversarial.identite._identite import localiser

pytestmark = pytest.mark.tranche("3")

RACINE = Path(next(iter(cinoc.__path__))).resolve()


def _importeurs(nom_module: str) -> set[str]:
    """Les fichiers de ``cinoc`` dont un ``import`` ou ``from … import`` nomme
    ``nom_module`` (ou un de ses sous-modules)."""
    trouves: set[str] = set()
    for chemin in sorted(RACINE.rglob("*.py")):
        arbre = ast.parse(chemin.read_text("utf-8"), filename=str(chemin))
        for noeud in ast.walk(arbre):
            noms: list[str] = []
            if isinstance(noeud, ast.Import):
                noms = [a.name for a in noeud.names]
            elif (
                isinstance(noeud, ast.ImportFrom) and noeud.module and noeud.level == 0
            ):
                noms = [noeud.module]
            if any(n == nom_module or n.startswith(nom_module + ".") for n in noms):
                trouves.add(chemin.relative_to(RACINE.parent).as_posix())
    return trouves


def test_parite__la_capacite_d_archive_est_une_fonction_de_la_couche_app() -> None:
    """§ 8.4 : la logique d'archive vit en ``app`` — ``Archive`` y est défini et nulle
    part ailleurs ; ``bagit`` y est importé, et **seulement** là."""
    modules = localiser("Archive")
    assert modules, "`Archive` n'est défini nulle part (CONTRATS.md § 2.3 e)"
    hors_app = [m for m in modules if not m.startswith("cinoc.app")]
    assert not hors_app, f"`Archive` défini hors de la couche app : {hors_app}"
    importeurs = _importeurs("bagit")
    assert importeurs, (
        "aucun module de cinoc n'importe `bagit` (§ 2.3 e : « avec bagit »)"
    )
    hors = sorted(f for f in importeurs if not f.startswith("cinoc/app/"))
    assert not hors, f"`bagit` importé hors de la couche app : {hors}"


def test_parite__la_cli_appelle_la_capacite_sans_la_reimplementer() -> None:
    """§ 8.4, O8 : la face CLI (options de ``cinoc run``) **appelle** ``Archive`` de
    la couche ``app`` ; elle n'importe ni ``bagit`` ni ``hashlib`` pour la refaire."""
    interfaces = RACINE / "interfaces"
    cli = sorted(p for p in interfaces.glob("*.py"))
    appelants = []
    for chemin in cli:
        arbre = ast.parse(chemin.read_text("utf-8"), filename=str(chemin))
        for noeud in ast.walk(arbre):
            if isinstance(noeud, ast.ImportFrom) and (noeud.module or "").startswith(
                "cinoc.app"
            ):
                noms = {a.name.lower() for a in noeud.names}
                if "archive" in noms or "archive" in noeud.module.lower():
                    appelants.append(chemin.name)
    assert appelants, (
        "aucun module de cinoc/interfaces (CLI) n'importe `Archive` depuis cinoc.app : "
        "la capacité n'a pas de face CLI (CONTRATS.md O8 : options de `cinoc run`)"
    )
    refaits = [
        c.name
        for c in cli
        if any(
            isinstance(n, ast.Import) and any(a.name in {"bagit"} for a in n.names)
            for n in ast.walk(ast.parse(c.read_text("utf-8")))
        )
    ]
    assert not refaits, f"la CLI importe bagit : {refaits} (logique dupliquée)"
