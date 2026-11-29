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
  compilées** chargées (``rapidfuzz``, ``numpy``, ``scipy``…) et les versions de
  leurs distributions, la plateforme, l'interpréteur. Deux runs de même définition
  donnent mêmes statistiques et scalaires (arithmétique exacte), quel que soit
  l'environnement ; l'écart d'environnement est **publié**. Les sorties
  inférentielles qui reposent sur des tirages ne se reproduisent que sous
  définition **et** environnement identiques (B8).
"""

from __future__ import annotations

import hashlib
import importlib.metadata as metadata
import logging
import platform
import re
import sys
import unicodedata
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from cinoc.domain.artifacts import native_json_bytes
from cinoc.domain.evaluation import EvaluationSpec
from cinoc.evaluation.archaic import resolve_archaic_list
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


#: Même index que ``pipeline.closure.DistributionIndex`` : ``evaluation`` n'importe
#: pas ``pipeline`` (couche 4), et la question — quelle distribution fournit cette
#: extension compilée — y est posée de l'autre côté.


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
        self._from_record: dict[str, str] | None = None
        for dist in metadata.distributions():
            fields = dist.metadata
            name, version = fields["Name"], fields["Version"]
            if name is None:
                continue
            if name in self._versions:
                continue  # la première trouvée sur ``sys.path`` fait foi
            self._versions[name] = version or ""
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


_COMPILED = (".so", ".pyd")


class ProtocolEnvironment(BaseModel):
    """L'environnement qui a calculé : extensions compilées chargées, leurs
    versions, plateforme, interpréteur (voir le module)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    system: str
    machine: str
    implementation: str
    python: str
    #: ``{distribution : version}`` de chaque distribution qui fournit une
    #: extension compilée **chargée**.
    distributions: dict[str, str] = Field(default_factory=dict)
    #: Chaque extension compilée chargée (nom de module, triés).
    extensions: tuple[str, ...] = ()

    @classmethod
    def current(cls) -> ProtocolEnvironment:
        """L'instantané du processus, à l'instant où on le demande."""
        extensions: list[str] = []
        for name, module in list(sys.modules.items()):
            if name.split(".", 1)[0] in sys.stdlib_module_names:
                continue
            file = getattr(module, "__file__", None)
            if file and file.endswith(_COMPILED):
                extensions.append(name)
        index = distribution_index()
        distributions: dict[str, str] = {}
        for name in extensions:
            dist = index.of(name.split(".", 1)[0])
            version = index.version(dist) if dist is not None else None
            if dist is not None and version is not None:
                distributions[dist] = version
        return cls(
            system=platform.system(),
            machine=platform.machine(),
            implementation=sys.implementation.name,
            python=platform.python_version(),
            distributions=dict(sorted(distributions.items())),
            extensions=tuple(sorted(extensions)),
        )


__all__ = ["ProtocolDefinition", "ProtocolEnvironment", "protocol_sources"]
