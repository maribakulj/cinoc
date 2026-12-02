"""Tranche 3 · mutualisation des blobs (§ 2.3 b, P13, O10).

- **Lien dur** : une écriture en place altère toutes les copies ; impossible entre
  systèmes de fichiers ; invisible à un test de lien symbolique (``st_nlink = 2``) ; le
  mode 0444 n'arrête pas root. Règle : seulement sur option ; sinon ``st_nlink > 1`` est
  refusé comme un lien.
- **Reflink** (copie-sur-écriture) : dépend du système de fichiers. Règle : par défaut,
  s'il existe.
- **Copie** : prend de la place. Règle : repli.
- **Tous** : un blob altéré touche chaque archive qui le partage. Règle : re-hachage à
  chaque lecture d'une archive scellée.

« reflink > copie » ne s'observe pas par un test portable : un clone copy-on-write
partage des extensions de disque, pas un inode. Ce qui s'observe, et que ces tests
posent : **par défaut** (reflink ou copie) le sac reçoit des fichiers **indépendants**
(``st_nlink == 1``, un inode qui n'est pas celui du cache) ; le lien dur n'existe que
**sur option** ; et un blob partagé par lien dur, altéré en place, est refusé dans
**chaque** archive qui le partage. Le nom de l'option est la forme attendue
(``mutualisation="lien_dur"``, ``allow_links``) : le contrat ne le fixe pas.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from cinoc.domain.errors import CinocError
from tests.adversarial.identite._identite import (
    monter_campagne,
    ouvrir,
    sceller,
)

pytestmark = pytest.mark.tranche("3")


def _blobs(archive: Path) -> list[Path]:
    return sorted(p for p in (archive / "data" / "objects").iterdir() if p.is_file())


def _inodes(dossier: Path) -> set[int]:
    return {p.stat().st_ino for p in dossier.rglob("*") if p.is_file()}


def test_mutualisation__par_defaut_des_fichiers_independants(tmp_path: Path) -> None:
    """§ 2.3 b : sans option, ni lien dur ni lien symbolique. Chaque fichier du sac a
    ``st_nlink == 1`` et un inode **qui n'est pas celui du cache** ; l'écrire en place
    ne touche pas le cache (reflink et copie sont copy-on-write ou distincts)."""
    campagne = monter_campagne(tmp_path / "campagne")
    destination = tmp_path / "archive"
    sceller(
        cache=campagne.cache,
        spec=campagne.spec,
        resultat=campagne.resultat,
        destination=destination,
    )
    fichiers = [p for p in destination.rglob("*") if p.is_file() or p.is_symlink()]
    assert fichiers
    assert not [p for p in fichiers if p.is_symlink()], "un lien symbolique dans le sac"
    partages = [
        str(p.relative_to(destination)) for p in fichiers if p.lstat().st_nlink > 1
    ]
    assert not partages, f"fichiers à plusieurs liens durs par défaut : {partages[:4]}"
    assert not (_inodes(destination) & _inodes(campagne.cache)), (
        "le sac partage un inode avec le cache : lien dur sans option"
    )
    blob = _blobs(destination)[0]
    avant = {p: p.read_bytes() for p in campagne.cache.rglob("*") if p.is_file()}
    with open(blob, "r+b") as flux:
        flux.write(b"X")
    assert {
        p: p.read_bytes() for p in campagne.cache.rglob("*") if p.is_file()
    } == avant, "écrire dans le sac a modifié le cache"


@pytest.mark.skipif(os.name != "posix", reason="inodes et liens durs POSIX")
def test_mutualisation__le_lien_dur_n_existe_que_sur_option(tmp_path: Path) -> None:
    """§ 2.3 b, O10 : avec l'option, les blobs du sac **sont** ceux du cache
    (``st_nlink >= 2``, même inode) ; la lecture, qui refuse ``st_nlink > 1`` hors
    option, les accepte quand l'option lui est donnée."""
    campagne = monter_campagne(tmp_path / "campagne")
    destination = tmp_path / "archive"
    sceller(
        cache=campagne.cache,
        spec=campagne.spec,
        resultat=campagne.resultat,
        destination=destination,
        mutualisation="lien_dur",
    )
    blob = _blobs(destination)[0]
    assert blob.stat().st_nlink >= 2 and blob.stat().st_ino in _inodes(campagne.cache)
    with pytest.raises(CinocError):
        ouvrir(destination)
    ouvrir(destination, allow_links=True)


@pytest.mark.skipif(os.name != "posix", reason="inodes et liens durs POSIX")
def test_mutualisation__blob_partage_altere_en_place_refuse_dans_chaque_archive(
    tmp_path: Path,
) -> None:
    """F7, § 2.3 b : deux archives scellées du même cache **avec lien dur** partagent
    leurs blobs. Un blob écrit en place par le chemin de l'une altère aussi l'autre :
    la lecture, qui re-hache, le refuse dans **les deux** — l'option de lien accordée,
    pour que le refus ne soit pas celui du lien."""
    campagne = monter_campagne(tmp_path / "campagne")
    premiere, seconde = tmp_path / "archive-1", tmp_path / "archive-2"
    for destination in (premiere, seconde):
        sceller(
            cache=campagne.cache,
            spec=campagne.spec,
            resultat=campagne.resultat,
            destination=destination,
            mutualisation="lien_dur",
        )
    ouvrir(premiere, allow_links=True)
    ouvrir(seconde, allow_links=True)
    blob = _blobs(premiere)[0]
    assert blob.stat().st_ino == (seconde / blob.relative_to(premiere)).stat().st_ino
    with open(blob, "r+b") as flux:  # en place : la même inode, donc les deux archives
        flux.write(b"X")
    for archive in (premiere, seconde):
        with pytest.raises(CinocError):
            ouvrir(archive, allow_links=True)
