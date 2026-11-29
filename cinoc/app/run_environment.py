"""L'environnement **du run** : l'union de ceux de ses étapes (couche 6, K4, D9).

Chaque record porte l'environnement du processus à la fin de son étape ; l'union de
ceux des étapes du run est un **blob** adressé par son SHA-256 — dans le cache et dans
l'archive —, et le manifeste en publie l'**empreinte** (``environment_sha256``), pas le
contenu : cent mille fichiers de modules n'ont pas à se lire dans un résultat.

L'union ne perd rien : un nom (module, bibliothèque, binaire) qu'on a vu sous deux
empreintes — des records relus d'un autre run, d'une autre machine — les garde
toutes deux, triées.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from cinoc.pipeline.fingerprint import StepEnvironment, canonical_json
from cinoc.pipeline.types import StepRecord


def run_environment(records: Iterable[StepRecord]) -> bytes | None:
    """Les octets (JSON canonique) de l'union des environnements de ``records``, ou
    ``None`` si aucun n'en porte (un run sans sonde)."""
    platforms: set[str] = set()
    modules: dict[str, set[str]] = {}
    libraries: dict[str, set[str]] = {}
    binaries: dict[str, set[str]] = {}
    seen = False
    for record in records:
        env = record.environment
        if env == StepEnvironment():
            continue
        seen = True
        platforms.add(
            canonical_json(
                {
                    "system": env.system,
                    "machine": env.machine,
                    "implementation": env.implementation,
                    "python": env.python,
                    "completeness": env.completeness,
                }
            ).decode()
        )
        for name, digest in env.modules.items():
            modules.setdefault(name, set()).add(digest)
        for path, digest in env.libraries.items():
            libraries.setdefault(path, set()).add(digest)
        for name, binary in env.binaries.items():
            binaries.setdefault(name, set()).add(
                canonical_json(binary.model_dump(mode="json")).decode()
            )
    if not seen:
        return None
    union: dict[str, Any] = {
        "platforms": sorted(platforms),
        "modules": {k: sorted(v) for k, v in sorted(modules.items())},
        "libraries": {k: sorted(v) for k, v in sorted(libraries.items())},
        "binaries": {k: sorted(v) for k, v in sorted(binaries.items())},
    }
    return canonical_json(union)


__all__ = ["run_environment"]
