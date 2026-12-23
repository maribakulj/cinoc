"""Résolution de la version de code estampillée dans les runs (couche 6).

Source unique : la version du paquet **installé**, sinon le fallback ``domain``
(``FALLBACK_VERSION``). Centralisé ici car la version entre dans la **provenance**
(`RunManifest`) — un concern d'``app`` — et était auparavant recopiée dans
plusieurs interfaces (CLI, web).

**Pourquoi « installé » n'allait pas de soi.** ``importlib.metadata`` parcourt
``sys.path`` et retient la **première** métadonnée trouvée. Une copie de travail
du dépôt y laisse un ``cinoc.egg-info`` — un artefact de build, figé au dernier
``pip install`` et jamais rafraîchi ensuite — qui passait devant le ``dist-info``
du venv. La même commande rendait donc deux versions selon l'endroit d'où on la
lançait ::

    depuis ~/cinoc          0.1.1.dev550+gc6622f883.d20260916   (egg-info)
    depuis ailleurs         0.1.1.dev505+gbc2f66da9.d20260910   (installé)

Le script console y aide : il pose ``sys.path[0] = ''``, donc le répertoire
courant passe en tête. Et sous ``pytest``, la racine du dépôt est sur
``sys.path`` **en absolu** — l'``egg-info`` est alors atteignable quel que soit
le répertoire courant. Écarter le seul répertoire courant n'aurait donc pas
suffi.

Deux conséquences, toutes deux vécues. La **clé de reprise** inclut la version :
le cache d'un banc était intégralement manqué au premier changement de
répertoire, et 120 unités déjà calculées — dont des appels d'API facturés — ont
été relancées pour rien. Et le ``RunManifest`` enregistrait **deux versions pour
un code identique**, ce qui contredit frontalement l'invariant de
reproductibilité (``CLAUDE.md`` §12).

**La règle retenue** : fait autorité la distribution réellement **installée**,
reconnue à son ``RECORD`` — le manifeste de fichiers que la PEP 376 impose à
toute installation, et que ``importlib.metadata`` expose publiquement. Un
``egg-info`` de copie de travail n'en a pas. À défaut de toute distribution
installée, on retient la première trouvée plutôt que rien : un installeur
exotique qui omettrait ``RECORD`` doit rester utilisable.

**Mais l'installation ne dit pas toujours quel code tourne.** Une installation
**éditable** (``pip install -e``, le mode de développement) ne copie aucun
module : sa métadonnée garde la version du jour de l'installation, et le code
chargé est celui de l'arbre source, quel que soit le commit où il est rendu
depuis. De même, ``PYTHONPATH`` vers un *worktree* fait tourner un autre code
que celui de la distribution installée. Dans ces deux cas, le ``RunManifest``
estampillait une version qui n'était pas celle du code exécuté (vécu : un run
lancé depuis le worktree ``51e79f1b`` portait ``0.1.1.dev918+g332bb4590``, la
version de l'installation éditable, des centaines de commits plus tôt).

**D'où l'ordre de résolution** (:func:`resolve_code_version`) :

1. le code chargé est celui qu'une distribution a **installé** (il figure dans
   son ``RECORD`` à l'endroit même d'où il est importé) → sa version ;
2. sinon, le code chargé vient d'un **arbre git** → la version que
   ``setuptools_scm`` donnerait à ce commit (``0.1.1.dev1136+g51e79f1b2``,
   suffixe ``.dAAAAMMJJ`` si des fichiers suivis sont modifiés), calculée par
   :func:`_version_git` sans que ``setuptools_scm`` soit requis à l'exécution ;
3. sinon, la métadonnée retenue comme plus haut, puis le fallback.

L'arbre est trouvé depuis le **fichier de ce module**, jamais depuis le
répertoire courant : l'indépendance au répertoire d'appel tient toujours. Et
la clé de reprise n'en dépend plus (D-279) : une version plus juste n'invalide
aucun cache.
"""

from __future__ import annotations

import re
import subprocess
from datetime import date
from functools import cache
from importlib.metadata import Distribution, PackageNotFoundError, distributions
from importlib.metadata import version as distribution_version
from pathlib import Path

from cinoc.domain._version_fallback import FALLBACK_VERSION


def _est_installee(distribution: Distribution) -> bool:
    """Vrai si la distribution provient d'une **installation**, pas d'un build.

    ``RECORD`` est le manifeste de fichiers qu'une installation écrit (PEP 376).
    Un ``*.egg-info`` laissé dans un arbre source n'en a aucun : c'est
    précisément ce qui le distingue d'un paquet posé par ``pip``.
    """
    try:
        return distribution.read_text("RECORD") is not None
    except OSError:  # métadonnée illisible : on ne peut rien en conclure
        return False


def _cinoc_distribution() -> Distribution | None:
    """La distribution ``cinoc`` qui fait autorité (installée, sinon la première)."""
    repli: Distribution | None = None
    for distribution in distributions(name="cinoc"):
        if not distribution.version:
            continue
        if _est_installee(distribution):
            return distribution
        if repli is None:
            repli = distribution
    return repli


#: Ce module, tel qu'il est chargé : c'est lui qui dit d'où vient le code.
_CE_MODULE = Path(__file__).resolve()
#: Son chemin relatif dans une distribution installée (``RECORD``).
_DANS_LA_DISTRIBUTION = "cinoc/app/versioning.py"
#: Racine de l'arbre source qui contient ce module (``<racine>/cinoc/app/``).
_RACINE = _CE_MODULE.parents[2]
#: ``git describe`` : ``<tag>-<distance>-g<nœud>[-dirty]``.
_DESCRIBE = re.compile(
    r"^(?P<tag>.+)-(?P<distance>\d+)-g(?P<noeud>[0-9a-f]+)(?P<sale>-dirty)?$"
)


def _porte_le_code_charge(distribution: Distribution) -> bool:
    """Vrai si ce module a été **installé** par ``distribution`` là où il est chargé.

    Faux pour une installation éditable (le ``RECORD`` ne liste qu'un chargeur,
    pas les modules) et pour un code importé d'ailleurs (``PYTHONPATH``).
    """
    if not any(str(f) == _DANS_LA_DISTRIBUTION for f in distribution.files or ()):
        return False
    try:
        installe = Path(str(distribution.locate_file(_DANS_LA_DISTRIBUTION))).resolve()
    except OSError:
        return False
    return installe == _CE_MODULE


def _version_suivante(version: str) -> str:
    """``0.1.0`` → ``0.1.1`` : la règle *guess-next-dev* de ``setuptools_scm``."""
    tete, _, dernier = version.rpartition(".")
    if not dernier.isdigit():
        return version
    return f"{tete}.{int(dernier) + 1}" if tete else str(int(dernier) + 1)


def _git(racine: Path, *args: str) -> str | None:
    try:
        sortie = subprocess.run(
            ["git", "-C", str(racine), *args],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):  # git absent, délai dépassé
        return None
    return sortie.stdout.strip() if sortie.returncode == 0 else None


def _version_git(racine: Path, aujourd_hui: date | None = None) -> str | None:
    """La version que ``setuptools_scm`` (``pyproject.toml``) donnerait à ``racine``.

    ``None`` si ``racine`` n'est pas un arbre git lisible. Mêmes règles que lui :
    sans tag numérique, ``FALLBACK_VERSION`` suivante, ``.dev<commits>`` ; avec un
    tag à distance nulle et un arbre propre, le tag ; sinon tag suivant,
    ``.dev<distance>`` ; le nœud
    en ``+g<hash>`` et ``.dAAAAMMJJ`` quand un fichier suivi est modifié.
    """
    if not (racine / ".git").exists():
        return None
    sale = _git(racine, "status", "--porcelain", "--untracked-files=no")
    if sale is None:
        return None
    jour = f".d{(aujourd_hui or date.today()):%Y%m%d}" if sale else ""
    decrit = _git(
        racine,
        "describe",
        "--dirty",
        "--tags",
        "--long",
        "--abbrev=9",
        "--match",
        "*[0-9]*",
    )
    tete = _DESCRIBE.match(decrit) if decrit else None
    if tete is None:
        noeud = _git(racine, "rev-parse", "--short=9", "HEAD")
        commits = _git(racine, "rev-list", "--count", "HEAD")
        if noeud is None or commits is None:
            return None
        return f"{_version_suivante(FALLBACK_VERSION)}.dev{commits}+g{noeud}{jour}"
    tag, distance = tete["tag"].removeprefix("v"), int(tete["distance"])
    if distance == 0 and not jour:
        return tag
    return f"{_version_suivante(tag)}.dev{distance}+g{tete['noeud']}{jour}"


@cache
def resolve_code_version() -> str:
    """Version du code ``cinoc`` **chargé** : installé, arbre git, sinon métadonnée.

    Indépendante du répertoire d'appel — voir le module pour l'ordre et sa raison.
    Calculée une fois par processus : le code chargé ne change pas en cours de route.
    """
    distribution = _cinoc_distribution()
    if distribution is not None and _porte_le_code_charge(distribution):
        return str(distribution.version)
    depuis_git = _version_git(_RACINE)
    if depuis_git is not None:
        return depuis_git
    return str(distribution.version) if distribution is not None else FALLBACK_VERSION


#: Extras qui ne servent qu'aux tests (outillage, oracles) : un run ne les
#: exécute jamais, leurs versions ne disent rien de ce qu'il a produit.
_EXTRAS_HORS_RUN = frozenset({"dev", "hipe-oracle"})
#: Nom de distribution en tête d'une exigence PEP 508 (``mistralai>=3,<4``).
_NOM = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_EXTRA = re.compile(r"""extra\s*==\s*["']([^"']+)["']""")


def dependencies_lock() -> dict[str, str]:
    """``{distribution: version}`` de ``cinoc`` et de ce qu'il peut faire tourner.

    La liste vient des **métadonnées** de ``cinoc`` (``Requires-Dist``), pas d'une
    table tenue à la main : dépendances de base (``numpy``, ``scipy``,
    ``rapidfuzz``, ``lxml``, ``pydantic``…) et extras d'exécution — donc le SDK
    de chaque moteur (``openai``, ``mistralai``, ``spacy``…). Seules les
    distributions **installées** y figurent, à leur version installée. Un SDK
    installé mais inutilisé par le run y figure aussi : la liste décrit
    l'environnement qui a produit le run, au complet, et ne dépend pas de ce
    qu'un processus a importé (le même run lancé du web et de la CLI a le même
    verrou). Les extras d'outillage (:data:`_EXTRAS_HORS_RUN`) n'y entrent pas.
    """
    distribution = _cinoc_distribution()
    if distribution is None:
        return {}
    noms: set[str] = set()
    for exigence in distribution.requires or ():
        tete = _NOM.match(exigence)
        if tete is None:
            continue
        extra = _EXTRA.search(exigence)
        if extra is not None and extra.group(1) in _EXTRAS_HORS_RUN:
            continue
        noms.add(tete.group(1).lower().replace("_", "-"))
    lock = {"cinoc": resolve_code_version()}
    for nom in sorted(noms):
        try:
            lock[nom] = distribution_version(nom)
        except PackageNotFoundError:
            continue
    return lock


__all__ = ["dependencies_lock", "resolve_code_version"]
