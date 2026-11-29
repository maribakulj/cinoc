"""Aucune distribution n'écrit le module d'une autre (K4, ``CONTRATS.md`` § 2.3 e).

Pour chaque environnement — celui de Cinoc (l'interpréteur courant) et celui des
oracles (``argv[1]``) — : chaque fichier de chaque distribution installée est
**unique** (aucun chemin n'est listé par le ``RECORD`` de deux distributions), et
``pip check`` est propre. Un module ``bagit`` fourni par deux distributions
(``bagit`` et ``ocrd-fork-bagit``) y serait refusé. S'exécute avec la bibliothèque
standard seule, dans chaque interpréteur.
"""

from __future__ import annotations

import json
import subprocess
import sys

_PROBE = """
import importlib.metadata as m, json
owners = {}
for dist in m.distributions():
    name = dist.metadata["Name"]
    for file in dist.files or ():
        if file.suffix in (".py", ".so", ".pyd") and ".." not in file.parts:
            owners.setdefault(str(file), set()).add(name)
print(json.dumps({k: sorted(v) for k, v in owners.items() if len(v) > 1}))
"""


def check(python: str) -> list[str]:
    problems = []
    done = subprocess.run(
        [python, "-I", "-c", _PROBE], capture_output=True, text=True, check=True
    )
    for path, owners in json.loads(done.stdout).items():
        problems.append(f"{python} : {path} écrit par {', '.join(owners)}")
    pip = subprocess.run(
        [python, "-m", "pip", "check"], capture_output=True, text=True, check=False
    )
    if pip.returncode != 0:
        problems.append(f"{python} : pip check : {pip.stdout.strip()}")
    return problems


def main() -> int:
    problems = [p for python in (sys.executable, *sys.argv[1:]) for p in check(python)]
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
