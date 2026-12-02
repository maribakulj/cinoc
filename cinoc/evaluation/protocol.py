"""Définition et environnement du **protocole** d'évaluation (K4, ``CONTRATS.md``
§ 2.3 d, I3, I5).

Deux objets, séparés comme le sont une question et la machine qui y répond :

- :class:`ProtocolDefinition` (**portable**) ``= H(spec des vues, définition de
  chaque métrique notée, contenu du profil de normalisation de chaque vue, version
  de la base Unicode, sha256 des .py SUR DISQUE de cinoc.domain, cinoc.formats et
  cinoc.evaluation, chemins relatifs triés)``. Elle ne dépend ni du corpus (son
  identité est à part) ni de l'histoire du processus : trois processus qui chargent
  des ensembles de modules différents ont la même définition, deux plateformes qui
  portent les mêmes sources aussi. Toute modification d'un ``.py`` de ces trois
  paquets la change — coût assumé — ; un fichier de ``reports`` ou d'``adapters`` n'y
  entre pas : le rapport et les moteurs ne décident d'aucune mesure.
- :class:`ProtocolEnvironment` (dépend de la plateforme) : les **extensions
  compilées de la fermeture du protocole** (``rapidfuzz``, ``numpy``, ``scipy``…,
  celles des distributions que ses sources importent, résolues par nom, jamais lues
  de ``sys.modules``) et les versions de ces distributions, la plateforme,
  l'interpréteur. Deux runs de même définition
  donnent mêmes statistiques et scalaires (arithmétique exacte), quel que soit
  l'environnement ; l'écart d'environnement est **publié**. Les sorties
  inférentielles qui reposent sur des tirages ne se reproduisent que sous
  définition **et** environnement identiques (B8).
"""

from __future__ import annotations

import ast
import hashlib
import logging
import platform
import sys
import time
import unicodedata
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from cinoc.domain.artifacts import native_json_bytes
from cinoc.domain.evaluation import EvaluationSpec
from cinoc.evaluation.archaic import resolve_archaic_list
from cinoc.evaluation.distributions import distribution_index
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.registry import MetricRegistry
from cinoc.evaluation.representations import view_profile

logger = logging.getLogger(__name__)

#: Les paquets dont les sources font le protocole : ce qui décide d'une mesure.
_PROTOCOL_PACKAGES = ("domain", "formats", "evaluation")
#: La racine du paquet ``cinoc`` (ce fichier est ``cinoc/evaluation/protocol.py``).
_CINOC = Path(__file__).resolve().parents[1]
#: Métriques dont la définition dépend de la liste de caractères archaïques.
_ARCHAIC_METRICS = frozenset({"air", "hcpr"})


def _sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def protocol_sources(root: Path = _CINOC) -> dict[str, str]:
    """``{chemin relatif : sha256}`` de **tous** les ``.py`` sur disque de
    ``domain``, ``formats`` et ``evaluation`` (``__pycache__`` ignoré). Le même
    arbre, ailleurs sur le disque, donne les mêmes chemins relatifs."""
    sources: dict[str, str] = {}
    for package in _PROTOCOL_PACKAGES:
        for path in sorted((root / package).rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            digest = _sha256(path)
            if digest is not None:
                sources[path.relative_to(root).as_posix()] = digest
    return sources


class ProtocolDefinition(BaseModel):
    """La définition portable d'un protocole d'évaluation (voir le module).

    ``digest`` est l'empreinte de **tout le reste** : c'est elle qu'une
    ``ObservationId`` cite et que deux résultats comparent. ``sources`` est
    l'empreinte agrégée des fichiers (le détail se relit du disque)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    views: tuple[dict[str, Any], ...]
    failure_policy: str
    metrics: dict[str, dict[str, Any]] = Field(default_factory=dict)
    profiles: dict[str, dict[str, Any] | None] = Field(default_factory=dict)
    archaic_list: str | None = None
    unicode_version: str
    sources: str
    digest: str

    @classmethod
    def of(
        cls,
        evaluation: EvaluationSpec,
        registry: MetricRegistry,
        metadata_: Mapping[str, str] | None = None,
    ) -> ProtocolDefinition:
        views = tuple(view.model_dump(mode="json") for view in evaluation.views)
        names = sorted({n for view in evaluation.views for n in view.metric_names})
        metrics: dict[str, dict[str, Any]] = {}
        for name in names:
            metric = registry.document_metric(name)
            metrics[name] = (
                {"unknown": True}
                if metric is None
                else metric.spec.model_dump(mode="json")
            )
        profiles: dict[str, dict[str, Any] | None] = {}
        for view in evaluation.views:
            if view.normalization_profile is None:
                continue
            try:
                profile = view_profile(view)
            except EvaluationError:
                profiles[view.normalization_profile] = None
                continue
            profiles[view.normalization_profile] = (
                None if profile is None else profile.as_dict()
            )
        archaic = None
        if _ARCHAIC_METRICS & set(names):
            archaic = "".join(
                sorted(
                    resolve_archaic_list((metadata_ or {}).get("archaic_list")).chars
                )
            )
        sources = hashlib.sha256(native_json_bytes(protocol_sources())).hexdigest()
        body: dict[str, Any] = {
            "views": views,
            "failure_policy": evaluation.failure_policy,
            "metrics": metrics,
            "profiles": profiles,
            "archaic_list": archaic,
            "unicode_version": unicodedata.unidata_version,
            "sources": sources,
        }
        digest = hashlib.sha256(native_json_bytes(body)).hexdigest()
        return cls(**body, digest=digest)


#: **Portée : le processus.** ``chemin → ((taille, mtime_ns, ctime_ns, inode), paquets
#: tiers importés)`` — la clé des autres empreintes : l'analyse AST de ~100 fichiers
#: coûte ~120 ms, et un fichier que ni sa taille, ni ses dates, ni son inode ne
#: trahissent n'est pas relu. Un fichier écrit depuis moins de deux secondes n'y entre
#: pas (granularité des horodatages).
_IMPORTS: dict[Path, tuple[tuple[int, int, int, int], frozenset[str]]] = {}
_RACY_NS = 2_000_000_000


def _file_imports(path: Path) -> frozenset[str]:
    """Les paquets de premier niveau importés par le fichier ``path`` (AST)."""
    try:
        stat = path.stat()
    except OSError:
        return frozenset()
    signature = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)
    known = _IMPORTS.get(path)
    if known is not None and known[0] == signature:
        return known[1]
    tops: set[str] = set()
    try:
        tree = ast.parse(path.read_bytes())
    except (OSError, SyntaxError, ValueError) as exc:
        logger.warning("[protocole] %s non lu : %s", path, exc)
        return frozenset()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            tops.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            tops.add(node.module.split(".", 1)[0])
    found = frozenset(tops)
    if time.time_ns() - stat.st_mtime_ns > _RACY_NS:
        _IMPORTS[path] = (signature, found)
    return found


def protocol_imports(root: Path = _CINOC) -> tuple[str, ...]:
    """Les paquets de premier niveau **tiers** que les sources du protocole
    importent (lus de l'AST, ``import`` dans une fonction compris, rien n'est
    importé) : la fermeture du protocole, hors ``cinoc`` et bibliothèque standard."""
    tops: set[str] = set()
    for package in _PROTOCOL_PACKAGES:
        for path in sorted((root / package).rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            tops.update(_file_imports(path))
    return tuple(
        sorted(t for t in tops if t != "cinoc" and t not in sys.stdlib_module_names)
    )


class ProtocolEnvironment(BaseModel):
    """L'environnement qui a calculé : les extensions compilées de la **fermeture du
    protocole**, leurs versions, plateforme, interpréteur (voir le module)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    system: str
    machine: str
    implementation: str
    python: str
    #: ``{distribution : version}`` de chaque distribution tierce que les sources
    #: du protocole importent et qui installe une extension compilée.
    distributions: dict[str, str] = Field(default_factory=dict)
    #: Chaque extension compilée de ces distributions (nom de module, triés).
    extensions: tuple[str, ...] = ()

    @classmethod
    def current(cls) -> ProtocolEnvironment:
        """L'environnement du protocole, **résolu par nom** : les distributions que
        ses sources importent, lues de l'index des distributions installées — jamais
        de ``sys.modules``. Deux runs de même spec le publient identique, quoi que le
        processus ait chargé d'autre."""
        index = distribution_index()
        distributions: dict[str, str] = {}
        extensions: set[str] = set()
        for top in protocol_imports():
            dist = index.of(top)
            version = index.version(dist) if dist is not None else None
            compiled = index.extensions(dist) if dist is not None else ()
            if dist is not None and version is not None and compiled:
                distributions[dist] = version
                extensions.update(compiled)
        return cls(
            system=platform.system(),
            machine=platform.machine(),
            implementation=sys.implementation.name,
            python=platform.python_version(),
            distributions=dict(sorted(distributions.items())),
            extensions=tuple(sorted(extensions)),
        )


__all__ = [
    "ProtocolDefinition",
    "ProtocolEnvironment",
    "protocol_imports",
    "protocol_sources",
]
