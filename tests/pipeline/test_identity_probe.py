"""Sondes d'identité : nom publié d'un fichier modifié, racines dynamiques.

Deux garanties de la tranche 3 (``CONTRATS.md``, « Après l'implémentation ») :

- ``modified_during_run`` publie le **nom** du module (ou de la bibliothèque, du
  binaire, du poids) et les deux empreintes — jamais un chemin absolu ;
- ``dynamic_modules`` : les modules qu'une brique importe dynamiquement sont des
  racines supplémentaires de sa fermeture de sources.
"""

from __future__ import annotations

import hashlib
import importlib
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from cinoc.domain.run import ModifiedFile
from cinoc.pipeline.closure import SourceProbe, file_sha256
from cinoc.pipeline.environment import IdentityProbe


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def test_a_modified_file_is_published_by_name_with_both_hashes(
    tmp_path: Path,
) -> None:
    source = tmp_path / "ce_pkg_profond.py"
    # newline="\n" : les octets que le test hache sont ceux qu'il écrit (Windows).
    source.write_text("A = 1\n", encoding="utf-8", newline="\n")
    probe = SourceProbe()
    assert probe.sha(source, "module", "ce_pkg.profond") == _sha("A = 1\n")
    assert probe.modified() == []
    source.write_text("A = 2  # modifié\n", encoding="utf-8", newline="\n")
    (changed,) = probe.modified()
    assert changed == ModifiedFile(
        kind="module",
        name="ce_pkg.profond",
        sha256_before=_sha("A = 1\n"),
        sha256_after=_sha("A = 2  # modifié\n"),
    )
    assert str(tmp_path) not in changed.model_dump_json()


def test_a_vanished_file_is_published_without_a_second_hash(tmp_path: Path) -> None:
    source = tmp_path / "poids.bin"
    source.write_bytes(b"0123")
    probe = SourceProbe()
    probe.sha(source, "weight", "poids.bin")
    source.unlink()
    (changed,) = probe.modified()
    assert (changed.kind, changed.name, changed.sha256_after) == (
        "weight",
        "poids.bin",
        None,
    )


def test_the_first_name_given_to_a_file_is_the_one_published(tmp_path: Path) -> None:
    source = tmp_path / "x.py"
    source.write_text("1\n", encoding="utf-8")
    probe = SourceProbe()
    probe.sha(source, "module", "a.x")
    probe.sha(source, "library", "x.py")
    source.write_text("22\n", encoding="utf-8")
    assert [(f.kind, f.name) for f in probe.modified()] == [("module", "a.x")]


def _package(root: Path) -> None:
    folder = root / "dyn_pkg"
    folder.mkdir()
    (folder / "__init__.py").write_text("", encoding="utf-8")
    (folder / "cible.py").write_text("CIBLE = 1\n", encoding="utf-8")
    (folder / "brique.py").write_text(
        "import importlib\n\n\n"
        "class Brique:\n"
        "    name = 'dyn:x'\n"
        "    version = '1'\n\n"
        "    def charger(self):\n"
        "        return importlib.import_module('dyn_pkg.' + 'cible')\n",
        encoding="utf-8",
    )


@pytest.fixture
def brique(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[object]:
    _package(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()
    module = importlib.import_module("dyn_pkg.brique")
    yield module.Brique()
    for name in [n for n in sys.modules if n.split(".")[0] == "dyn_pkg"]:
        del sys.modules[name]


def test_a_dynamic_import_is_invisible_without_the_declaration(brique: object) -> None:
    computed = IdentityProbe().computed_definition(brique, {})
    assert sorted(computed.files) == ["dyn_pkg/__init__.py", "dyn_pkg/brique.py"]


def test_dynamic_modules_are_extra_roots_of_the_closure(
    brique: object, tmp_path: Path
) -> None:
    brique.dynamic_modules = ("dyn_pkg.cible",)  # type: ignore[attr-defined]
    probe = IdentityProbe()
    computed = probe.computed_definition(brique, {})
    assert sorted(computed.files) == [
        "dyn_pkg/__init__.py",
        "dyn_pkg/brique.py",
        "dyn_pkg/cible.py",
    ]
    target = tmp_path / "dyn_pkg" / "cible.py"
    assert computed.files["dyn_pkg/cible.py"] == file_sha256(target)
    # Un fichier déclaré dynamique qui change change la définition calculée.
    target.write_text("CIBLE = 2\n", encoding="utf-8")
    again = IdentityProbe().computed_definition(brique, {})
    assert again.sources != computed.sources
