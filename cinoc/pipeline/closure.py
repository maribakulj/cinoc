"""Les **sources sur disque** d'une brique : résolution sans import et fermeture
statique des imports (K4, ``CONTRATS.md`` § 2.3 c, N5).

Deux outils, un même principe : **ne jamais exécuter ce qu'on identifie**.

- :class:`NameResolver` résout un nom de module en fichier par les chercheurs de
  ``sys.meta_path`` (``finder.find_spec(nom, chemins du parent)``), **composant par
  composant**. ``importlib.util.find_spec("a.b")`` importerait ``a`` pour lire son
  ``__path__`` : il exécuterait l'``__init__`` d'un paquet qu'on ne fait que
  nommer. Résoudre par **nom** (et non par le chemin que le run précédent avait
  noté) est aussi ce qui voit un module que le processus courant résout ailleurs
  — autre venv, homonyme plus tôt dans ``sys.path``.
- :class:`SourceProbe` en tire la **fermeture statique** d'une brique : le graphe
  des ``import`` lus à l'AST, depuis son module, limité à sa distribution (le
  paquet de premier niveau de la brique ; pour une brique du socle, les paquets
  ``cinoc`` atteints). Elle hache les fichiers **atteints** — pas ceux qu'un
  processus a chargés : trois processus qui chargent des ensembles de modules
  différents ont la même fermeture. Un ``import`` dans le corps d'une fonction que
  le run n'appelle pas compte : c'est ce qui fait changer le comportement de la
  brique quand on l'appelle.

**Limite écrite.** Un import dynamique (``importlib.import_module(nom_calculé)``)
échappe à l'AST ; un paquet qui **modifie son ``__path__``** à l'exécution fait
charger des fichiers que la résolution statique ne voit pas. Le second est
**étiqueté** (``resolution_statique``) au lieu d'être tu ; le premier relève de la
brique, qui déclare ses modules dynamiques — sans quoi la vérification de
l'identité (invariants A, I1) échoue.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.metadata as metadata
import logging
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib.machinery import ModuleSpec
from pathlib import Path
from typing import Literal

from cinoc.domain.run import ModifiedFile

logger = logging.getLogger(__name__)

#: Ce qu'un nom publié désigne (``ModifiedFile.kind``).
Kind = Literal["module", "library", "binary", "weight"]

#: Étiquette d'une fermeture que la résolution statique ne peut pas garantir.
STATIC_RESOLUTION = "resolution_statique"

#: Ce que cherche un chercheur et ne trouve pas, ou ne sait pas dire : ces erreurs
#: veulent dire « je n'ai pas ce nom », jamais « la résolution est cassée ».
_FINDER_ERRORS = (ImportError, AttributeError, ValueError, OSError, TypeError)

def is_stdlib(name: str) -> bool:
    """Le module de premier niveau de ``name`` est de la bibliothèque standard."""
    return name.split(".", 1)[0] in sys.stdlib_module_names


#: **Portée : le processus.** ``(chemin, mtime, ctime, taille, inode) → sha256`` : un
#: fichier que ni son contenu ni ses métadonnées n'ont touché depuis le dernier calcul
#: n'est pas relu, d'un run à l'autre (``ctime`` change à toute écriture et ne se
#: falsifie pas par ``utime``). **Portée : le run** (:class:`SourceProbe`) : chaque
#: fichier est haché une fois, puis re-contrôlé à la fin (:meth:`SourceProbe.modified`).
_SHA_BY_STAT: dict[tuple[str, int, int, int, int], str] = {}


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


def _signature(path: Path) -> tuple[int, int, int] | None:
    """``(taille, mtime_ns, inode)`` : ce qui dit qu'un fichier n'a pas bougé."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_size, stat.st_mtime_ns, stat.st_ino)


def file_sha256(path: Path) -> str | None:
    """SHA-256 des octets de ``path``, ou ``None`` s'il ne se lit pas."""
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (str(path), stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino)
    known = _SHA_BY_STAT.get(key)
    if known is not None:
        return known
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
    except OSError:
        return None
    _SHA_BY_STAT[key] = digest.hexdigest()
    return _SHA_BY_STAT[key]


class NameResolver:
    """Nom de module → ``ModuleSpec``, **sans rien importer**, mémoïsé.

    Le résultat dépend de ``sys.meta_path`` et ``sys.path`` à l'instant de la
    question : un résolveur vit le temps d'un run, pas d'un processus.
    """

    def __init__(self) -> None:
        self._specs: dict[str, ModuleSpec | None] = {}

    def find(self, name: str) -> ModuleSpec | None:
        """La spec de ``name``, ``None`` si aucun chercheur ne la connaît.

        Chaque composant est résolu par **les chercheurs de** ``sys.meta_path`` avec
        les chemins du **parent** : ni ``importlib.util.find_spec`` (qui importe le
        parent), ni ``sys.modules`` (qui dit ce que le processus a chargé, pas ce
        qu'il trouverait aujourd'hui)."""
        if name in self._specs:
            return self._specs[name]
        spec: ModuleSpec | None = None
        parent, _, _ = name.rpartition(".")
        search: Iterable[str] | None = None
        resolvable = True
        if parent:
            parent_spec = self.find(parent)
            search = (
                None if parent_spec is None else parent_spec.submodule_search_locations
            )
            resolvable = search is not None
        if resolvable:
            for finder in tuple(sys.meta_path):
                find = getattr(finder, "find_spec", None)
                if find is None:
                    continue
                try:
                    spec = find(name, None if search is None else list(search))
                except _FINDER_ERRORS as exc:
                    logger.debug("[closure] %r : chercheur %r : %s", name, finder, exc)
                    continue
                if spec is not None:
                    break
        self._specs[name] = spec
        return spec

    def origin(self, name: str) -> Path | None:
        """Le fichier que ``name`` désigne (``.py``, ``.so``, ``.pyd``…), ou
        ``None`` : introuvable, intégré, gelé, ou paquet d'espace de noms."""
        spec = self.find(name)
        if spec is None or not spec.has_location or not spec.origin:
            return None
        path = Path(spec.origin)
        return path if path.is_file() else None

    def package_dir(self, name: str) -> Path | None:
        """Le dossier d'un paquet (``None`` pour un module simple)."""
        spec = self.find(name)
        locations = None if spec is None else spec.submodule_search_locations
        return Path(next(iter(locations))) if locations else None


@dataclass(frozen=True)
class SourceClosure:
    """Ce que la fermeture statique d'une brique a atteint."""

    #: ``{chemin relatif au dossier du paquet de premier niveau : sha256}``.
    files: dict[str, str] = field(default_factory=dict)
    #: ``{distribution tierce atteinte : version}``.
    distributions: dict[str, str] = field(default_factory=dict)
    #: ``resolution_statique`` quand la résolution ne garantit pas la fermeture.
    labels: tuple[str, ...] = ()

    @property
    def digest(self) -> str | None:
        """``H`` des ``(chemin relatif, sha256)`` triés ; ``None`` sans fichier."""
        if not self.files:
            return None
        digest = hashlib.sha256()
        for name in sorted(self.files):
            digest.update(f"{name}\0{self.files[name]}\n".encode())
        return digest.hexdigest()


class SourceProbe:
    """Fermetures statiques de sources, mémoïsées **pour un run** : chaque fichier
    est lu, analysé et haché une fois, quel que soit le nombre de briques qui
    l'atteignent."""

    def __init__(self, resolver: NameResolver | None = None) -> None:
        self.resolver = resolver if resolver is not None else NameResolver()
        self._sha: dict[Path, str | None] = {}
        #: ``{fichier : (sha256, (taille, mtime_ns, inode))}`` au moment du hachage.
        self._seen: dict[Path, tuple[str, tuple[int, int, int]]] = {}
        #: ``{fichier : (nature, nom)}`` : sous quel nom un fichier est publié s'il
        #: change (le premier nom donné fait foi) — jamais son chemin.
        self._names: dict[Path, tuple[Kind, str]] = {}
        self._imports: dict[Path, tuple[tuple[str, ...], bool]] = {}
        self._closures: dict[tuple[str, tuple[str, ...]], SourceClosure] = {}

    def sha(self, path: Path, kind: Kind, name: str) -> str | None:
        """SHA-256 du fichier, une fois par run (**portée : ce run**). ``kind`` et
        ``name`` disent sous quel nom le fichier est publié s'il change."""
        self._names.setdefault(path, (kind, name))
        if path not in self._sha:
            self._sha[path] = file_sha256(path)
            stat = _signature(path)
            if self._sha[path] is not None and stat is not None:
                self._seen[path] = (str(self._sha[path]), stat)
        return self._sha[path]

    def modified(self) -> list[ModifiedFile]:
        """Les fichiers hachés dans ce run dont le contenu a **changé depuis** : à
        la fin du run, chacun est re-contrôlé (taille, ``mtime_ns``, inode) et
        re-haché si l'un d'eux a bougé. Chaque entrée porte le nom publié du fichier
        (module, bibliothèque, binaire, poids) et les deux empreintes, jamais son
        chemin. Limite publiée : une écriture qui garde la taille, la date et
        l'inode échappe à ce contrôle (``ctime`` la trahit côté cache de processus,
        pas ici)."""
        changed = []
        for path, (digest, stat) in self._seen.items():
            if _signature(path) == stat:
                continue
            after = file_sha256(path)
            if after != digest:
                kind, name = self._names[path]
                changed.append(
                    ModifiedFile(
                        kind=kind, name=name, sha256_before=digest, sha256_after=after
                    )
                )
        return sorted(changed, key=lambda f: (f.kind, f.name))

    def closure(
        self, module_name: str, dynamic: tuple[str, ...] = ()
    ) -> SourceClosure:
        """La fermeture statique des imports depuis ``module_name``, plus celle des
        ``dynamic`` : les modules que la brique déclare importer dynamiquement
        (``dynamic_modules``), racines supplémentaires traitées comme des imports
        statiques — dans le paquet de la brique, leurs fichiers entrent dans la
        fermeture ; ailleurs, leur distribution."""
        key = (module_name, dynamic)
        if key not in self._closures:
            self._closures[key] = self._build(module_name, dynamic)
        return self._closures[key]

    # -- construction ---------------------------------------------------------

    def _build(self, start: str, dynamic: tuple[str, ...]) -> SourceClosure:
        top = start.split(".", 1)[0]
        labels: set[str] = set()
        files: dict[Path, str] = {}
        outside: set[str] = set()
        pending = [start]
        for name in dynamic:
            if name.split(".", 1)[0] == top:
                pending.append(name)
            elif not is_stdlib(name):
                outside.add(name.split(".", 1)[0])
        seen: set[str] = set()
        while pending:
            name = pending.pop()
            if name in seen:
                continue
            seen.add(name)
            parent, _, _ = name.rpartition(".")
            if parent:
                pending.append(parent)  # importer a.b exécute a/__init__
            path = self.resolver.origin(name)
            if path is None:
                if name == start:
                    path = self._loaded_file(name)
                    if path is not None:
                        labels.add(STATIC_RESOLUTION)
                if path is None:
                    continue
            if path.suffix != ".py":
                continue  # extension compilée : ni source ni imports à lire
            digest = self.sha(path, "module", name)
            if digest is None:
                continue
            files[path] = digest
            names, dynamic_path = self._imports_of(
                path, name, self._is_package(name), top
            )
            if dynamic_path:
                labels.add(STATIC_RESOLUTION)
            for imported in names:
                imported_top = imported.split(".", 1)[0]
                if imported_top == top:
                    pending.append(imported)
                elif not is_stdlib(imported):
                    outside.add(imported_top)
        return SourceClosure(
            files=self._relative(files, top),
            distributions=self._third_party(outside),
            labels=tuple(sorted(labels)),
        )

    def _loaded_file(self, name: str) -> Path | None:
        """Repli : le fichier du module **chargé** sous ce nom (paquet dont la
        résolution statique ne retrouve pas la brique)."""
        module = sys.modules.get(name)
        file = getattr(module, "__file__", None)
        path = Path(file) if file else None
        return path if path is not None and path.is_file() else None

    def _is_package(self, name: str) -> bool:
        spec = self.resolver.find(name)
        return spec is not None and spec.submodule_search_locations is not None

    def _imports_of(
        self, path: Path, name: str, is_package: bool, top: str
    ) -> tuple[tuple[str, ...], bool]:
        """Les modules nommés par les ``import`` de ``path`` (partout dans le
        fichier, corps de fonctions compris), et si le fichier touche ``__path__``."""
        cached = self._imports.get(path)
        if cached is not None:
            return cached
        try:
            tree = ast.parse(path.read_bytes(), filename=str(path))
        except (OSError, SyntaxError, ValueError) as exc:
            logger.warning("[closure] %s non analysé : %s", path, exc)
            self._imports[path] = ((), False)
            return self._imports[path]
        package = name if is_package else name.rpartition(".")[0]
        names: set[str] = set()
        dynamic_path = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == "__path__":
                dynamic_path = True
            elif isinstance(node, ast.Import):
                names.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                base = self._absolute(node, package)
                if base is None:
                    continue
                names.add(base)
                for alias in node.names:
                    # ``from a import b`` : ``b`` est peut-être un sous-module.
                    if (
                        alias.name != "*"
                        and base.split(".", 1)[0] == top
                        and self.resolver.find(f"{base}.{alias.name}") is not None
                    ):
                        names.add(f"{base}.{alias.name}")
        result = (tuple(sorted(names)), dynamic_path)
        self._imports[path] = result
        return result

    @staticmethod
    def _absolute(node: ast.ImportFrom, package: str) -> str | None:
        """Le nom absolu d'un ``from … import`` (relatif compris)."""
        if node.level == 0:
            return node.module
        parts = package.split(".") if package else []
        keep = len(parts) - (node.level - 1)
        if keep < 0:
            return None
        base = ".".join(parts[:keep])
        if node.module:
            return f"{base}.{node.module}" if base else node.module
        return base or None

    def _relative(self, files: dict[Path, str], top: str) -> dict[str, str]:
        """Chemins relatifs au dossier qui **contient** le paquet de premier
        niveau : le même arbre, ailleurs sur le disque, donne les mêmes noms."""
        package = self.resolver.package_dir(top)
        origin = self.resolver.origin(top)
        if package is not None:
            anchor = package.parent
        elif origin is not None:
            anchor = origin.parent
        else:
            anchor = None
        relative: dict[str, str] = {}
        for path, digest in files.items():
            if anchor is not None:
                try:
                    relative[path.relative_to(anchor).as_posix()] = digest
                    continue
                except ValueError:
                    pass
            relative[path.name] = digest  # module chargé hors du paquet résolu
        return relative

    def _third_party(self, tops: set[str]) -> dict[str, str]:
        """``{distribution : version}`` des paquets tiers atteints, hors ``cinoc``
        (la version du paquet n'entre pas dans une définition)."""
        index = distribution_index()
        found: dict[str, str] = {}
        for top in sorted(tops):
            if top == "cinoc" or self.resolver.find(top) is None:
                continue
            dist = index.of(top)
            version = index.version(dist) if dist is not None else None
            if dist is not None and version is not None and dist.lower() != "cinoc":
                found[dist] = version
        return found


__all__ = [
    "STATIC_RESOLUTION",
    "DistributionIndex",
    "Kind",
    "NameResolver",
    "SourceClosure",
    "SourceProbe",
    "distribution_index",
    "file_sha256",
    "is_stdlib",
]
