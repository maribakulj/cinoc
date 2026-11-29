"""Appeler l'**environnement des oracles** (K4) depuis les tests d'oracle.

dinglehopper et OCR-D tirent ``ocrd-fork-bagit``, qui fournit le module ``bagit`` que
Cinoc (dépendance ``bagit``) fournit aussi : deux distributions qui écrivent le même
fichier ne cohabitent pas dans un environnement. Les oracles vivent donc dans un
**venv à part** (``CINOC_ORACLE_PYTHON`` : son interpréteur), et les tests les
invoquent **par sous-processus** (``_oracle_worker.py``). Aucun attendu d'oracle n'a
changé : seul l'endroit où dinglehopper s'exécute.

``CINOC_REQUIRE_ORACLES=1`` (job CI ``oracle``) : un oracle absent est un échec
nommé, jamais un saut silencieux.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

PYTHON = "CINOC_ORACLE_PYTHON"
REQUIRED = "CINOC_REQUIRE_ORACLES"
_WORKER = Path(__file__).with_name("_oracle_worker.py")


def oracle_python() -> str:
    """L'interpréteur du venv d'oracles, ou saut (échec si l'oracle est requis)."""
    python = os.environ.get(PYTHON)
    if python and Path(python).is_file():
        return python
    message = f"{PYTHON} non posée : pas d'environnement d'oracles."
    if os.environ.get(REQUIRED):
        pytest.fail(message + f" ({REQUIRED} est posée : l'oracle est requis.)")
    pytest.skip(message)


def call(op: str, **payload: Any) -> Any:
    """Exécute ``op`` dans le venv d'oracles ; rend sa réponse JSON."""
    done = subprocess.run(
        [oracle_python(), "-I", str(_WORKER)],
        input=json.dumps({"op": op, **payload}),
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    if done.returncode != 0:
        raise AssertionError(f"oracle {op!r} : {done.stderr[-1500:]}")
    return json.loads(done.stdout)
