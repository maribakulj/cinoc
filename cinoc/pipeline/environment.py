"""L'identité d'exécution lue sur la machine : définition calculée, instantané du
processus, validation (K4, ``CONTRATS.md`` § 2.3 c, § 2.2).

Une seule classe, :class:`IdentityProbe`, vit **le temps d'un run** : elle mémoïse
ce qui coûte (chaque fichier haché une fois, chaque binaire résolu et interrogé une
fois, chaque module résolu par son nom une fois). Trois services :

- :meth:`~IdentityProbe.computed_definition` — la partie calculée de la définition
  d'une brique : fermeture statique de ses sources, fichiers de poids, distributions
  tierces, sortie complète de ``--version`` de ses binaires (couche calculée,
  indépendante de ce que le processus a chargé) ;
- :meth:`~IdentityProbe.snapshot` — l'instantané du processus (``StepEnvironment``) :
  chaque fichier de module hors bibliothèque standard de ``sys.modules``, chaque
  bibliothèque partagée mappée (``/proc/self/maps``), chaque binaire que la brique
  déclare lancer avec ses bibliothèques ;
- :meth:`~IdentityProbe.mismatches` — la **validation** d'un instantané enregistré :
  chaque élément est **résolu par son nom** dans le processus courant (jamais par le
  chemin enregistré, qui dirait toujours « intact » d'un module que ce processus
  résout ailleurs) et re-haché.

**Plateformes.** Linux : bibliothèques mappées par ``/proc/self/maps``, bibliothèques
d'un binaire par ``ld.so --list`` (l'interpréteur ELF du binaire). macOS : ``otool -L``
pour un binaire ; les bibliothèques mappées du processus ne se listent pas, donc
l'instantané dit ``partiel``. Ailleurs : ``partiel`` aussi. Les bibliothèques ouvertes
par ``dlopen`` dans un sous-processus échappent à ``ld.so --list`` (limite O4).
"""

from __future__ import annotations

import logging
import platform
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, cast, get_args

from cinoc.domain.errors import AdapterStepError
from cinoc.domain.layout import LayoutTextLevel
from cinoc.domain.run import ModifiedFile
from cinoc.pipeline.closure import (
    Kind,
    NameResolver,
    SourceProbe,
    is_stdlib_path,
    loaded_file,
)
from cinoc.pipeline.fingerprint import (
    BinaryEnvironment,
    ComputedDefinition,
    StepEnvironment,
)

logger = logging.getLogger(__name__)

#: Plafond d'une sonde ``--version`` ou ``ld.so --list``.
_PROBE_SECONDS = 20.0
#: Une bibliothèque partagée : ``libfoo.so``, ``libfoo.so.1.2``, ``mod.cpython-….so``.
_SHARED = re.compile(r"\.so(\.|$)")
#: Ce que ``ld.so --list`` écrit d'une bibliothèque résolue : ``nom => /chemin (0x…)``
#: ou, pour l'interpréteur lui-même, ``/chemin (0x…)``.
_LD_LINE = re.compile(r"^\s*(?:\S+\s+=>\s+)?(/\S+)\s+\(0x[0-9a-f]+\)\s*$")
_LD_MISSING = re.compile(r"^\s*(\S+)\s+=>\s+not found\s*$")
#: ``otool -L`` : un chemin absolu par ligne, suivi de ``(compatibility …)``.
_OTOOL_LINE = re.compile(r"^\s+(/\S+)\s+\(")
_ABSENT = "absent"
_UNKNOWN = "inconnue"


def _layout_text_level(module: object) -> LayoutTextLevel:
    """Le niveau texte que ``module`` déclare (``present`` sans déclaration) ; une
    valeur hors du vocabulaire est refusée, jamais corrigée."""
    declared = getattr(module, "layout_text_level", "present")
    if declared not in get_args(LayoutTextLevel):
        raise AdapterStepError(
            f"{type(module).__name__} : layout_text_level {declared!r} inconnu "
            f"({', '.join(get_args(LayoutTextLevel))})."
        )
    return cast(LayoutTextLevel, declared)


class IdentityProbe:
    """Lectures d'identité d'un run, mémoïsées (voir le module)."""

    def __init__(self) -> None:
        self.sources = SourceProbe()
        self._which: dict[str, str | None] = {}
        self._versions: dict[str, str] = {}
        self._libraries: dict[str, dict[str, str]] = {}
        self._current_modules: dict[str, str | None] = {}
        self._snapshot: tuple[tuple[int, int], StepEnvironment] | None = None

    @property
    def resolver(self) -> NameResolver:
        return self.sources.resolver

    def modified(self) -> list[ModifiedFile]:
        """Les fichiers de ce run modifiés **pendant** qu'il tournait, par nom."""
        return self.sources.modified()

    # -- fichiers, binaires ---------------------------------------------------

    def sha(self, path: Path, kind: Kind, name: str) -> str | None:
        """SHA-256 du fichier, une fois par run (``None`` : illisible) ; ``name``
        est le nom sous lequel il est publié s'il change."""
        return self.sources.sha(path, kind, name)

    def executable(self, name: str) -> str | None:
        """Le binaire ``name`` tel que ``shutil.which`` le résout aujourd'hui."""
        if name not in self._which:
            self._which[name] = shutil.which(name)
        return self._which[name]

    def binary_version(self, name: str) -> str:
        """La sortie **complète** de ``<binaire> --version`` (``absent`` si le nom
        n'est pas dans le ``PATH``, ``inconnue`` si le binaire ne répond pas)."""
        if name not in self._versions:
            path = self.executable(name)
            self._versions[name] = (
                _ABSENT if path is None else self._run_version(path)
            )
        return self._versions[name]

    @staticmethod
    def _run_version(path: str) -> str:
        try:
            done = subprocess.run(
                [path, "--version"],
                capture_output=True,
                timeout=_PROBE_SECONDS,
                check=False,
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            logger.warning("[identité] %s --version : %s", path, exc)
            return _UNKNOWN
        text = (done.stdout + b"\n" + done.stderr).decode("utf-8", "replace")
        lines = [line.rstrip() for line in text.strip().splitlines()]
        return "\n".join(lines) or _UNKNOWN

    # -- la définition calculée ----------------------------------------------

    def computed_definition(
        self, module: object, settings: Mapping[str, object]
    ) -> ComputedDefinition:
        """La partie calculée de la définition de la brique ``module`` : sources,
        poids, binaires, faits. Elle ne dépend **pas** de la présence d'un cache : un
        run sans cache publie la même définition que le même run avec cache.

        Les racines de la fermeture des sources sont le module de la brique et les
        ``dynamic_modules`` qu'elle déclare (imports que l'AST ne voit pas)."""
        name = type(module).__module__
        closure = self.sources.closure(name, _dynamic_modules(module))
        labels = set(closure.labels)
        weights: dict[str, str] = {}
        paths = getattr(module, "weight_paths", None)
        if callable(paths):
            for path in paths(dict(settings)):
                weights[Path(path).name] = (
                    self.sha(Path(path), "weight", Path(path).name) or _ABSENT
                )
        else:
            labels.add("poids_non_declares")
        facts = getattr(module, "identity_facts", None)
        return ComputedDefinition(
            sources=closure.digest,
            files=closure.files,
            weights=weights,
            distributions=closure.distributions,
            binaries={
                name: self.binary_version(name) for name in binary_names(module)
            },
            facts={str(k): str(v) for k, v in dict(facts()).items()}
            if callable(facts)
            else {},
            labels=tuple(sorted(labels)),
            preserves_region_ids=getattr(module, "preserves_region_ids", False)
            is True,
            layout_text_level=_layout_text_level(module),
        )

    # -- l'instantané ---------------------------------------------------------

    def snapshot(self, binaries: tuple[str, ...] = ()) -> StepEnvironment:
        """L'instantané du processus, avec les ``binaries`` que l'étape lance."""
        base = self._process()
        if not binaries:
            return base
        return base.model_copy(
            update={"binaries": {name: self._binary(name) for name in sorted(binaries)}}
        )

    def _process(self) -> StepEnvironment:
        """L'instantané du processus **sans binaire**, recalculé seulement quand
        le processus a chargé quelque chose depuis le dernier (un module ou une
        bibliothèque partagée de plus)."""
        maps = _read_maps() if sys.platform == "linux" else b""
        key = (len(sys.modules), maps.count(b".so"))
        if self._snapshot is not None and self._snapshot[0] == key:
            return self._snapshot[1]
        modules: dict[str, str] = {}
        for name, module in list(sys.modules.items()):
            if name == "__main__":
                continue
            file = loaded_file(module)  # jamais d'attribut d'un module paresseux
            if not file:
                continue
            path = Path(file)
            if name.split(".", 1)[0] in sys.stdlib_module_names and is_stdlib_path(
                path
            ):
                continue  # la bibliothèque standard, par emplacement
            digest = self.sha(path, "module", name)
            if digest is not None:
                modules[name] = digest
        libraries: dict[str, str] = {}
        for path in _mapped_libraries(maps.decode("utf-8", "replace")):
            digest = self.sha(path, "library", path.name)
            if digest is not None:
                libraries[str(path)] = digest
        environment = StepEnvironment(
            system=platform.system(),
            machine=platform.machine(),
            implementation=sys.implementation.name,
            python=platform.python_version(),
            completeness="complet" if sys.platform == "linux" else "partiel",
            modules=modules,
            libraries=libraries,
        )
        self._snapshot = (key, environment)
        return environment

    def _binary(self, name: str) -> BinaryEnvironment:
        path = self.executable(name)
        if path is None:
            return BinaryEnvironment()
        return BinaryEnvironment(
            path=path,
            sha256=self.sha(Path(path), "binary", name),
            libraries=self._binary_libraries(path),
        )

    def _binary_libraries(self, path: str) -> dict[str, str]:
        """``{chemin : sha256}`` des bibliothèques que ``path`` charge."""
        if path not in self._libraries:
            found: dict[str, str] = {}
            for library in _list_libraries(path):
                digest = (
                    self.sha(Path(library), "library", Path(library).name)
                    if library.startswith("/")
                    else None
                )
                found[library] = digest or _ABSENT
            self._libraries[path] = found
        return self._libraries[path]

    # -- la validation --------------------------------------------------------

    def mismatches(self, recorded: StepEnvironment) -> list[str]:
        """Ce qui, dans l'instantané ``recorded``, n'est plus ce que **ce**
        processus trouve : chaque élément est résolu **par son nom**, jamais par
        le chemin enregistré. Vide : le record peut être relu."""
        now = {
            "système": platform.system(),
            "machine": platform.machine(),
            "implémentation": sys.implementation.name,
            "interpréteur": platform.python_version(),
        }
        before = {
            "système": recorded.system,
            "machine": recorded.machine,
            "implémentation": recorded.implementation,
            "interpréteur": recorded.python,
        }
        differences = [
            f"{what} : {before[what]!r} → {now[what]!r}"
            for what in now
            if before[what] != now[what]
        ]
        for name, digest in recorded.modules.items():
            if self._current_module(name) != digest:
                differences.append(f"module {name}")
        for path, digest in recorded.libraries.items():
            if self.sha(Path(path), "library", Path(path).name) != digest:
                differences.append(f"bibliothèque {path}")
        for name, was in recorded.binaries.items():
            if self._binary(name) != was:
                differences.append(f"binaire {name}")
        return differences

    def _current_module(self, name: str) -> str | None:
        """Le SHA-256 du fichier que ``name`` désigne **dans ce processus**.

        Un module **déjà chargé** est ce que le processus utilise : son fichier fait
        foi (deux ``conftest.py`` chargés par ``pytest`` sous un même nom ne se
        départagent pas par ``sys.path``). Sinon — le cas d'un module que le record
        cite et que ce processus n'a pas importé — il est **résolu par son nom** par
        les chercheurs de ``sys.meta_path``, sans rien importer : jamais par le chemin
        enregistré, qui dirait « intact » d'un module que ce processus résout ailleurs
        (autre venv, homonyme plus tôt dans ``sys.path``)."""
        if name not in self._current_modules:
            file = loaded_file(sys.modules.get(name))
            path = Path(file) if file and Path(file).is_file() else None
            if path is None:
                path = self.resolver.origin(name)
            self._current_modules[name] = (
                None if path is None else self.sha(path, "module", name)
            )
        return self._current_modules[name]


def _dynamic_modules(module: object) -> tuple[str, ...]:
    """Les ``dynamic_modules`` que la brique déclare (attribut facultatif, par
    duck-typing) : les modules qu'elle importe par ``importlib.import_module`` et
    que l'AST ne voit pas."""
    declared = getattr(module, "dynamic_modules", ())
    if isinstance(declared, str) or not isinstance(declared, (tuple, list)):
        return ()
    return tuple(sorted({str(name) for name in declared}))


def binary_names(module: object) -> tuple[str, ...]:
    """Les **noms** de binaires qu'un module déclare (``system_binaries()``, hook
    facultatif). Cinoc les résout par ``shutil.which`` et lance **lui-même**
    ``--version`` : seul le nom compte, pas ce que le module en dit."""
    probe = getattr(module, "system_binaries", None)
    if not callable(probe):
        return ()
    declared = probe()
    names = declared.keys() if isinstance(declared, Mapping) else declared
    return tuple(sorted({str(name) for name in names}))


# -- système ------------------------------------------------------------------


def _read_maps() -> bytes:
    try:
        with open("/proc/self/maps", "rb") as handle:
            return handle.read()
    except OSError:
        return b""


def _mapped_libraries(maps: str) -> list[Path]:
    """Les bibliothèques partagées mappées (fichiers qui existent encore)."""
    found: set[Path] = set()
    for line in maps.splitlines():
        parts = line.split(None, 5)
        if len(parts) < 6:
            continue
        path = Path(parts[5].removesuffix(" (deleted)"))
        if _SHARED.search(path.name) and path.is_file():
            found.add(path)
    return sorted(found)


def _elf_interpreter(path: str) -> str | None:
    """Le chargeur dynamique (``PT_INTERP``) d'un exécutable ELF, ``None`` sinon
    (script, binaire statique ou autre format)."""
    try:
        with open(path, "rb") as handle:
            header = handle.read(64)
            if header[:4] != b"\x7fELF":
                return None
            is64 = header[4] == 2
            order: Literal["little", "big"] = "little" if header[5] == 1 else "big"

            def word(data: bytes, at: int, size: int) -> int:
                return int.from_bytes(data[at : at + size], order)

            phoff = word(header, 32, 8) if is64 else word(header, 28, 4)
            phentsize = word(header, 54, 2) if is64 else word(header, 42, 2)
            phnum = word(header, 56, 2) if is64 else word(header, 44, 2)
            handle.seek(phoff)
            table = handle.read(phentsize * phnum)
            for index in range(phnum):
                entry = table[index * phentsize : (index + 1) * phentsize]
                if word(entry, 0, 4) != 3:  # PT_INTERP
                    continue
                offset = word(entry, 8, 8) if is64 else word(entry, 4, 4)
                size = word(entry, 32, 8) if is64 else word(entry, 16, 4)
                handle.seek(offset)
                return handle.read(size).split(b"\0", 1)[0].decode()
    except (OSError, IndexError, UnicodeDecodeError):
        return None
    return None


def _list_libraries(path: str) -> list[str]:
    """Les bibliothèques qu'un binaire charge. Linux : ``ld.so --list`` ; macOS :
    ``otool -L`` ; ailleurs, rien (l'instantané dit alors ``partiel``). Une
    bibliothèque que le chargeur ne trouve pas est rendue sous son seul nom."""
    command: list[str] = []
    if sys.platform == "linux":
        loader = _elf_interpreter(path)
        if loader is not None:
            command = [loader, "--list", path]
    elif sys.platform == "darwin":
        command = ["otool", "-L", path]
    if not command:
        return []
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=_PROBE_SECONDS,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("[identité] %s : %s", " ".join(command), exc)
        return []
    libraries: list[str] = []
    for line in done.stdout.splitlines():
        found = (_OTOOL_LINE if sys.platform == "darwin" else _LD_LINE).match(line)
        if found is not None:
            libraries.append(found.group(1))
            continue
        missing = _LD_MISSING.match(line)
        if missing is not None:
            libraries.append(missing.group(1))
    return sorted(set(libraries))


__all__ = ["IdentityProbe", "binary_names"]
