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
import functools
import hashlib
import logging
import sys
import sysconfig
import time
from dataclasses import dataclass, field
from importlib.machinery import (
    BYTECODE_SUFFIXES,
    EXTENSION_SUFFIXES,
    SOURCE_SUFFIXES,
    ExtensionFileLoader,
    FileFinder,
    ModuleSpec,
    SourceFileLoader,
    SourcelessFileLoader,
)
from pathlib import Path
from typing import Literal

from cinoc.domain.run import ModifiedFile
from cinoc.evaluation.distributions import DistributionIndex, distribution_index

logger = logging.getLogger(__name__)

#: Ce qu'un nom publié désigne (``ModifiedFile.kind``).
Kind = Literal["module", "library", "binary", "weight"]

#: Étiquette d'une fermeture que la résolution statique ne peut pas garantir.
STATIC_RESOLUTION = "resolution_statique"

#: Ce que cherche un chercheur et ne trouve pas, ou ne sait pas dire : ces erreurs
#: veulent dire « je n'ai pas ce nom », jamais « la résolution est cassée ».
_FINDER_ERRORS = (
    ImportError,
    AttributeError,
    ValueError,
    OSError,
    TypeError,
    LookupError,
)

@functools.cache
def _stdlib_roots() -> tuple[Path, ...]:
    """Les répertoires de la bibliothèque standard de l'interpréteur."""
    roots = {
        Path(sysconfig.get_path(key)).resolve() for key in ("stdlib", "platstdlib")
    }
    return tuple(sorted(roots))


def is_stdlib_path(path: Path) -> bool:
    """``path`` est sous les répertoires de la bibliothèque standard (``sysconfig``
    ``stdlib`` / ``platstdlib``), hors ``site-packages`` qu'une installation
    système y range parfois."""
    try:
        resolved = path.resolve()
    except OSError:
        return False
    if {"site-packages", "dist-packages"} & set(resolved.parts):
        return False
    return any(resolved.is_relative_to(root) for root in _stdlib_roots())


def is_stdlib(name: str, resolver: NameResolver | None = None) -> bool:
    """Le module ``name`` est de la bibliothèque standard — **par emplacement** : son
    nom est un nom de la bibliothèque standard **et** le fichier que la résolution
    par nom lui trouve est sous ses répertoires (ou n'en a pas : intégré, gelé).
    Un homonyme placé ailleurs, plus tôt dans ``sys.path``, n'en est pas un."""
    top = name.split(".", 1)[0]
    if top not in sys.stdlib_module_names:
        return False
    spec = (resolver if resolver is not None else NameResolver()).find(top)
    if spec is None or not spec.has_location or not spec.origin:
        return True
    return is_stdlib_path(Path(spec.origin))


def loaded_file(module: object) -> str | None:
    """Le ``__file__`` d'un module **chargé**, lu dans son dictionnaire : un module
    paresseux (``importlib.util.LazyLoader``) s'exécute à la première lecture d'un
    attribut — identifier un module ne l'exécute jamais."""
    try:
        namespace = object.__getattribute__(module, "__dict__")
    except AttributeError:
        return None
    file = namespace.get("__file__")
    return file if isinstance(file, str) and file else None


#: **Portée : le processus.** ``(chemin, mtime, ctime, taille, inode) → sha256`` : un
#: fichier que ni son contenu ni ses métadonnées n'ont touché depuis le dernier calcul
#: n'est pas relu, d'un run à l'autre (sous POSIX ``ctime`` change à toute écriture et
#: ne se falsifie pas par ``utime`` ; sous Windows c'est la date de **création** et la
#: clé repose sur ``mtime``, la taille et l'inode — l'index de fichier NTFS, non nul
#: dès Python 3.5 —, d'où la garde « racy » ci-dessous). **Portée : le run**
#: (:class:`SourceProbe`) : chaque fichier est haché une fois, puis re-contrôlé à la
#: fin (:meth:`SourceProbe.modified`).
_SHA_BY_STAT: dict[tuple[str, int, int, int, int], str] = {}

#: Un fichier modifié depuis **moins** de ce délai (ns) à l'instant où on le hache est
#: « racy » : les horodatages d'un système de fichiers ont une granularité (jusqu'à
#: ~15 ms sous NTFS, 2 s sur FAT) et, sous Windows, ``st_ctime`` est la date de
#: **création** — une réécriture de même taille dans le même tick garde la clé
#: ``(mtime, taille, inode)``. Un tel fichier n'entre pas dans le cache de processus,
#: et la fin de run le re-hache toujours (comme git pour ses entrées « racy »).
_RACY_NS = 2_000_000_000


def _is_racy(mtime_ns: int) -> bool:
    return time.time_ns() - mtime_ns < _RACY_NS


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
    hexdigest = digest.hexdigest()
    if not _is_racy(stat.st_mtime_ns):
        _SHA_BY_STAT[key] = hexdigest
    return hexdigest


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
        search: list[str] | None = None
        resolvable = True
        if parent:
            search = self._locations(parent, name.rpartition(".")[2])
            resolvable = search is not None
        if resolvable:
            for finder in tuple(sys.meta_path):
                find = getattr(finder, "find_spec", None)
                if find is None:
                    continue
                try:
                    spec = find(name, search)
                except LookupError:
                    # ``PathFinder`` lit ``sys.modules[parent]`` pour bâtir un paquet
                    # d'espace de noms : un parent non importé le rend illisible.
                    spec = self._by_directories(name, search)
                except _FINDER_ERRORS as exc:
                    logger.debug("[closure] %r : chercheur %r : %s", name, finder, exc)
                    continue
                if spec is not None:
                    break
        self._specs[name] = spec
        return spec

    @staticmethod
    def _by_directories(name: str, search: list[str] | None) -> ModuleSpec | None:
        """``PathFinder`` sans ``sys.modules`` : chaque dossier de ``search`` est
        interrogé par un ``FileFinder`` ; un module ou paquet ordinaire l'emporte, sinon
        les dossiers « portions » forment un paquet d'espace de noms (liste simple)."""
        details = [
            (ExtensionFileLoader, EXTENSION_SUFFIXES),
            (SourceFileLoader, SOURCE_SUFFIXES),
            (SourcelessFileLoader, BYTECODE_SUFFIXES),
        ]
        portions: list[str] = []
        for entry in search or ():
            try:
                found = FileFinder(entry, *details).find_spec(name)
            except _FINDER_ERRORS as exc:
                logger.debug("[closure] %r : dossier %s : %s", name, entry, exc)
                continue
            if found is None:
                continue
            if found.loader is not None:
                return found
            portions.extend(found.submodule_search_locations or ())
        if not portions:
            return None
        spec = ModuleSpec(name, None, is_package=True)
        spec.submodule_search_locations = portions
        return spec

    def _locations(self, parent: str, child: str) -> list[str] | None:
        """Où chercher ``child`` dans ``parent`` : les emplacements de la spec du
        parent, ``None`` si le parent n'est pas un paquet.

        Les emplacements d'un paquet d'**espace de noms** se recalculent à la lecture
        depuis ``sys.modules[<parent du parent>]`` : un parent que le processus n'a
        pas importé les rend illisibles (``KeyError``). Ils se déduisent alors de
        ceux du parent, comme le fait ``PathFinder`` : chaque dossier ``child`` de
        chacun d'eux."""
        spec = self.find(parent)
        raw = None if spec is None else spec.submodule_search_locations
        if raw is None:
            return None
        try:
            return list(raw)
        except LookupError:
            grandparent, _, base = parent.rpartition(".")
            above = (
                self._locations(grandparent, base) if grandparent else list(sys.path)
            )
            return [
                str(Path(entry, base))
                for entry in above or ()
                if Path(entry, base).is_dir()
            ]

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
        #: Fichiers hachés alors qu'ils venaient d'être écrits (voir ``_RACY_NS``).
        self._racy: set[Path] = set()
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
                if _is_racy(stat[1]):
                    self._racy.add(path)
        return self._sha[path]

    def modified(self) -> list[ModifiedFile]:
        """Les fichiers hachés dans ce run dont le contenu a **changé depuis** : à
        la fin du run, chacun est re-contrôlé (taille, ``mtime_ns``, inode) et
        re-haché si l'un d'eux a bougé. Chaque entrée porte le nom publié du fichier
        (module, bibliothèque, binaire, poids) et les deux empreintes, jamais son
        chemin. Un fichier écrit dans les deux secondes qui précèdent son hachage
        est toujours re-haché. Limite publiée : une écriture qui garde la taille, la
        date et l'inode d'un fichier plus ancien échappe à ce contrôle."""
        changed = []
        for path, (digest, stat) in self._seen.items():
            if _signature(path) == stat and path not in self._racy:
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
        index = distribution_index()
        labels: set[str] = set()
        files: dict[Path, tuple[str, str]] = {}  # chemin → (paquet, sha256)
        outside: set[str] = set()
        pending = [start]

        def reach(imported: str, own_top: str) -> None:
            """Où mène un ``import`` : le même paquet (ses sources), la bibliothèque
            standard (rien), une distribution installée (son nom et sa version), ou
            un module **local** — ni stdlib ni installé — dont les sources entrent."""
            imported_top = imported.split(".", 1)[0]
            if imported_top == own_top:
                pending.append(imported)
            elif imported_top == "cinoc" or is_stdlib(imported, self.resolver):
                return
            elif index.of(imported_top) is not None:
                outside.add(imported_top)
            else:
                pending.append(imported)

        for name in dynamic:
            reach(name, top)
        seen: set[str] = set()
        while pending:
            name = pending.pop()
            if name in seen:
                continue
            seen.add(name)
            own_top = name.split(".", 1)[0]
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
            files[path] = (own_top, digest)
            names, dynamic_path = self._imports_of(
                path, name, self._is_package(name), own_top
            )
            if dynamic_path:
                labels.add(STATIC_RESOLUTION)
            for imported in names:
                reach(imported, own_top)
        return SourceClosure(
            files=self._relative(files),
            distributions=self._third_party(outside),
            labels=tuple(sorted(labels)),
        )

    def _loaded_file(self, name: str) -> Path | None:
        """Repli : le fichier du module **chargé** sous ce nom (paquet dont la
        résolution statique ne retrouve pas la brique)."""
        file = loaded_file(sys.modules.get(name))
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

    def _relative(self, files: dict[Path, tuple[str, str]]) -> dict[str, str]:
        """Chemins relatifs au dossier qui **contient** le paquet de premier
        niveau de chaque fichier : le même arbre, ailleurs sur le disque, donne les
        mêmes noms."""
        anchors: dict[str, Path | None] = {}
        relative: dict[str, str] = {}
        for path, (own_top, digest) in files.items():
            if own_top not in anchors:
                package = self.resolver.package_dir(own_top)
                origin = self.resolver.origin(own_top)
                anchors[own_top] = (
                    package.parent
                    if package is not None
                    else origin.parent
                    if origin is not None
                    else None
                )
            anchor = anchors[own_top]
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
    "is_stdlib_path",
    "loaded_file",
]
