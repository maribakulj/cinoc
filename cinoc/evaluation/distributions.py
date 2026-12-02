"""Les distributions installées, sans rien importer (couche 3).

Un seul index, que ``evaluation`` (l'environnement du protocole) et ``pipeline`` (les
dépendances d'une brique) interrogent : quel paquet d'import de premier niveau
vient de quelle distribution, à quelle version, avec quelles extensions compilées.
"""

from __future__ import annotations

import importlib.metadata as metadata
import re
import sys
from pathlib import PurePosixPath

#: Suffixes d'une extension compilée.
_COMPILED = (".so", ".pyd")


class DistributionIndex:
    """Nom d'import de premier niveau → distribution installée, et sa version.

    ``importlib.metadata.packages_distributions()`` lit le ``RECORD`` de **chaque**
    distribution (~125 ms) pour répondre à des questions qui portent sur une
    vingtaine de paquets. Ici : une lecture du ``METADATA`` de chaque distribution
    (nom, version) et de son ``top_level.txt`` quand elle en a un ; le ``RECORD``
    d'une distribution qui n'en a pas n'est lu que si la question l'exige, une fois.
    """

    def __init__(self) -> None:
        self._declared: dict[str, str] = {}
        self._versions: dict[str, str] = {}
        self._normalized: dict[str, str] = {}
        self._silent: list[metadata.Distribution] = []
        self._dists: dict[str, metadata.Distribution] = {}
        self._extensions: dict[str, tuple[str, ...]] = {}
        self._from_record: dict[str, str] | None = None
        for dist in metadata.distributions():
            fields = dist.metadata
            name, version = fields["Name"], fields["Version"]
            if name is None:
                continue
            if name in self._versions:
                continue  # la première trouvée sur ``sys.path`` fait foi
            self._versions[name] = version or ""
            self._dists[name] = dist
            self._normalized[_normalize(name)] = name
            tops = (dist.read_text("top_level.txt") or "").split()
            for top in tops:
                self._declared.setdefault(top, name)
            if not tops:
                self._silent.append(dist)

    def of(self, top: str) -> str | None:
        """La distribution qui fournit le paquet de premier niveau ``top``."""
        if top in self._declared:
            return self._declared[top]
        guess = self._normalized.get(_normalize(top))
        if guess is not None:
            return guess
        if self._from_record is None:  # une fois : le RECORD des silencieuses
            self._from_record = {}
            for dist in self._silent:
                owner = str(dist.metadata["Name"])
                for line in (dist.read_text("RECORD") or "").splitlines():
                    first = line.split(",", 1)[0].split("/", 1)[0]
                    if first and not first.endswith((".dist-info", ".pth", "..")):
                        self._from_record.setdefault(first.removesuffix(".py"), owner)
        return self._from_record.get(top)

    def version(self, distribution: str) -> str | None:
        return self._versions.get(distribution)

    def extensions(self, distribution: str) -> tuple[str, ...]:
        """Les modules compilés (``.so``, ``.pyd``) que ``distribution`` installe,
        nommés comme on les importe, lus de son ``RECORD`` : rien n'est chargé, et le
        résultat ne dépend pas de ce que le processus a importé."""
        if distribution in self._extensions:
            return self._extensions[distribution]
        dist = self._dists.get(distribution)
        names: set[str] = set()
        for entry in () if dist is None else dist.files or ():
            parts = PurePosixPath(str(entry)).parts
            if not parts[-1].endswith(_COMPILED) or any("." in p for p in parts[:-1]):
                continue  # ``numpy.libs/…`` : une bibliothèque, pas un module
            names.add(".".join((*parts[:-1], parts[-1].split(".", 1)[0])))
        self._extensions[distribution] = tuple(sorted(names))
        return self._extensions[distribution]


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


#: L'index des distributions, par ``sys.path`` : rien ne le change tant que
#: ``sys.path`` ne change pas.
_INDEX: dict[tuple[str, ...], DistributionIndex] = {}


def distribution_index() -> DistributionIndex:
    key = tuple(sys.path)
    if key not in _INDEX:
        _INDEX.clear()
        _INDEX[key] = DistributionIndex()
    return _INDEX[key]


__all__ = ["DistributionIndex", "distribution_index"]
