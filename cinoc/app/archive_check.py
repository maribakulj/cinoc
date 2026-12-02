"""La vérification d'un sac BagIt scellé (couche 6, K4) : ce que la lecture refuse.

Séparée de :mod:`cinoc.app.archive` (budget). Toute lecture appelle :func:`verify` ;
elle ne rend rien, elle **lève** ``ArchiveError`` à la moindre anomalie — sac altéré,
fichier hors des manifestes (à la racine aussi), lien symbolique, lien dur hors
option, ``fetch.txt``, manifeste qui sort du sac, tags altérés, empreinte racine
différente de l'ancre fournie. L'ancre n'est comparée **que si elle est fournie** :
c'est l'appelant qui dit ensuite « authenticité confirmée » ou « intégrité seulement ».
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import bagit

from cinoc.domain.artifacts import compute_content_hash
from cinoc.domain.errors import CinocError

_DATA = "data"
_MANIFEST = "manifest-sha256.txt"
_TAGMANIFEST = "tagmanifest-sha256.txt"
#: Ce que la racine d'un sac peut contenir : les fichiers de tags standard.
_ROOT_TAGS = frozenset({"bagit.txt", "bag-info.txt", _DATA})


class ArchiveError(CinocError):
    """Une archive n'est pas ce qu'elle prétend être, ou ne peut pas être scellée."""



def parse_manifest(path: Path) -> dict[str, str]:
    """``{chemin : sha256}`` d'un manifeste BagIt."""
    entries: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise ArchiveError(f"{path.name} illisible : {exc}") from exc
    for line in lines:
        if not line.strip():
            continue
        digest, _, name = line.strip().partition(" ")
        name = name.strip()
        if not name or name.startswith("/") or ".." in Path(name).parts:
            raise ArchiveError(f"{path.name} : entrée hors du sac ({name!r}).")
        entries[name] = digest
    return entries


def verify(path: Path, anchor: str | None, allow_links: bool) -> None:
    """Toutes les vérifications structurelles d'un sac (voir le module)."""
    if not path.is_dir():
        raise ArchiveError(f"{path} : pas un dossier.")
    if (path / "fetch.txt").exists():
        raise ArchiveError(f"{path} : fetch.txt — une archive ne télécharge rien.")
    strays = sorted(
        entry.name
        for entry in path.iterdir()
        if entry.name not in _ROOT_TAGS
        and not (
            entry.name.startswith(("manifest-", "tagmanifest-"))
            and entry.name.endswith(".txt")
        )
    )
    if strays:
        raise ArchiveError(
            f"{path} : fichier(s) à la racine hors des manifestes et des tags "
            f"standard : {', '.join(strays[:5])}."
        )
    for folder, folders, files in os.walk(path, followlinks=False):
        for name in [*folders, *files]:
            entry = Path(folder) / name
            if entry.is_symlink():
                raise ArchiveError(f"{entry} : lien symbolique refusé.")
            if (
                not allow_links
                and entry.is_file()
                and entry.lstat().st_nlink > 1
            ):
                raise ArchiveError(
                    f"{entry} : plusieurs liens durs (st_nlink > 1) — refusé comme un "
                    "lien (archive scellée avec sharing='lien_dur' ? allow_links)."
                )
    payload = parse_manifest(path / _MANIFEST)
    if any(not name.startswith(f"{_DATA}/") for name in payload):
        raise ArchiveError(f"{path} : le manifeste nomme un fichier hors de data/.")
    try:
        bagit.Bag(str(path)).validate(processes=1, fast=False)
    except Exception as exc:  # noqa: BLE001 - toute erreur de ``bagit`` est un refus typé
        # ``bagit`` lève des ``BagError`` — mais aussi des ``ValueError`` sur un
        # ``Payload-Oxum`` illisible, des ``UnicodeError``… : tout refus de lecture
        # d'une archive est une ``CinocError`` (D5).
        raise ArchiveError(f"{path} : {exc}") from exc
    _verify_tags(path)
    if anchor is not None:
        root = hashlib.sha256((path / _TAGMANIFEST).read_bytes()).hexdigest()
        if root != anchor:
            raise ArchiveError(
                f"{path} : empreinte racine {root[:12]}… ≠ ancre {anchor[:12]}… — "
                "l'archive n'est pas celle dont l'empreinte a été publiée."
            )


def _verify_tags(path: Path) -> None:
    """Les fichiers de tags (``bagit.txt``, ``bag-info.txt``, manifestes) sont ceux
    que le ``tagmanifest`` liste : un contrôle de Cinoc, qui ne s'en remet pas à la
    version de ``bagit`` pour le faire."""
    listed = parse_manifest(path / _TAGMANIFEST)
    present = {e.name for e in path.iterdir() if e.is_file()} - {_TAGMANIFEST}
    if present != set(listed):
        raise ArchiveError(
            f"{path} : tags hors tagmanifest ou manquants "
            f"({sorted(present ^ set(listed))[:5]})."
        )
    for name, digest in listed.items():
        if compute_content_hash((path / name).read_bytes()) != digest:
            raise ArchiveError(f"{path} : {name} diffère de son empreinte de tag.")


__all__ = ["ArchiveError", "parse_manifest", "verify"]
