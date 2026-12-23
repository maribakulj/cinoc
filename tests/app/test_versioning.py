"""``code_version`` ne doit pas dépendre de l'endroit d'où on lance.

Elle entre dans la **clé de reprise** et dans le ``RunManifest`` : deux valeurs
pour un même code, c'est un cache manqué sans raison et un manifeste qui
contredit l'invariant de reproductibilité (``CLAUDE.md`` §12).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

from cinoc.app import versioning
from cinoc.app.versioning import (
    _est_installee,
    _porte_le_code_charge,
    _version_git,
    resolve_code_version,
)
from cinoc.domain._version_fallback import FALLBACK_VERSION


@pytest.fixture(autouse=True)
def _version_recalculee():
    """``resolve_code_version`` est calculée une fois par processus : chaque test
    repart d'un cache vide, et n'en laisse pas un faux aux suivants."""
    resolve_code_version.cache_clear()
    yield
    resolve_code_version.cache_clear()


@pytest.fixture
def hors_arbre_git(monkeypatch: pytest.MonkeyPatch) -> None:
    """Le code chargé ne vient pas d'un arbre git : seule la métadonnée parle."""
    monkeypatch.setattr(versioning, "_version_git", lambda *_a, **_k: None)


class _Fausse:
    """Tient lieu de ``Distribution`` : seuls ``version`` et ``RECORD`` comptent."""

    def __init__(self, version: str, *, record: str | None) -> None:
        self.version = version
        self._record = record

    def read_text(self, nom: str) -> str | None:
        return self._record if nom == "RECORD" else None

    files = None  # ni module listé : installation éditable ou artefact


def test_un_egg_info_de_copie_de_travail_n_est_pas_une_installation() -> None:
    """C'est tout le discriminant : la PEP 376 impose ``RECORD`` à une
    installation, un artefact de build n'en a pas."""
    assert not _est_installee(_Fausse("9.9.9", record=None))
    assert _est_installee(_Fausse("1.0.0", record="cinoc/__init__.py,,"))


def test_l_installation_l_emporte_sur_l_artefact(
    monkeypatch: pytest.MonkeyPatch,
    hors_arbre_git: None,
) -> None:
    """L'ordre de ``sys.path`` ne doit plus décider de la version.

    Ici l'artefact est rendu **en premier** — le cas réel, puisque le script
    console pose le répertoire courant en tête de ``sys.path``.
    """
    monkeypatch.setattr(
        "cinoc.app.versioning.distributions",
        lambda **_: iter(
            (
                _Fausse("9.9.9-artefact", record=None),
                _Fausse("1.2.3-installee", record="cinoc/__init__.py,,"),
            )
        ),
    )
    assert resolve_code_version() == "1.2.3-installee"


def test_sans_installation_l_artefact_sert_de_repli(
    monkeypatch: pytest.MonkeyPatch,
    hors_arbre_git: None,
) -> None:
    """Un installeur qui omettrait ``RECORD`` doit rester utilisable : mieux
    vaut une version imparfaite que le fallback, qui affirmerait à tort que le
    paquet n'est pas installé."""
    monkeypatch.setattr(
        "cinoc.app.versioning.distributions",
        lambda **_: iter((_Fausse("9.9.9-artefact", record=None),)),
    )
    assert resolve_code_version() == "9.9.9-artefact"


def test_la_version_ne_bouge_pas_selon_le_repertoire(tmp_path: Path) -> None:
    avant = Path.cwd()
    depuis_racine = resolve_code_version()
    try:
        os.chdir(tmp_path)
        depuis_ailleurs = resolve_code_version()
    finally:
        os.chdir(avant)
    assert depuis_racine == depuis_ailleurs


def test_metadonnee_locale_ignoree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Une métadonnée de copie de travail ne doit rien changer, où qu'elle soit
    dans ``sys.path`` — y compris quand elle n'est **pas** le répertoire
    courant, ce que sait faire ``pytest`` en y ajoutant la racine du dépôt.
    """
    piege = tmp_path / "cinoc.egg-info"
    piege.mkdir()
    (piege / "PKG-INFO").write_text(
        "Metadata-Version: 2.1\nName: cinoc\nVersion: 9.9.9-piege\n",
        encoding="utf-8",
    )
    attendu = resolve_code_version()
    monkeypatch.syspath_prepend(str(tmp_path))
    obtenu = resolve_code_version()
    assert obtenu == attendu
    assert "piege" not in obtenu


def test_sans_paquet_installe_le_fallback(
    monkeypatch: pytest.MonkeyPatch, hors_arbre_git: None
) -> None:
    """Aucune métadonnée trouvable → ``FALLBACK_VERSION``, qui dit précisément
    « paquet non installé » — pas la version d'un artefact périmé."""
    monkeypatch.setattr("cinoc.app.versioning.distributions", lambda **_: iter(()))
    assert resolve_code_version() == FALLBACK_VERSION


# -- Le code chargé, pas l'installation (installation éditable, PYTHONPATH) ----


class _Installee:
    """Une distribution installée qui liste ce module, chargé d'un endroit donné."""

    version = "1.2.3-installee"
    files = (versioning._DANS_LA_DISTRIBUTION,)

    def __init__(self, emplacement: Path) -> None:
        self._emplacement = emplacement

    def read_text(self, nom: str) -> str | None:
        return "cinoc/app/versioning.py,," if nom == "RECORD" else None

    def locate_file(self, relatif: str) -> Path:
        return self._emplacement


def test_le_code_installe_garde_la_version_installee(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Une installation ordinaire (roue) : le module chargé est celui qu'elle a
    posé, sa version fait foi, sans consulter git."""
    monkeypatch.setattr(
        versioning,
        "distributions",
        lambda **_: iter((_Installee(versioning._CE_MODULE),)),
    )
    monkeypatch.setattr(
        versioning, "_version_git", lambda *_a, **_k: pytest.fail("git consulté")
    )
    assert resolve_code_version() == "1.2.3-installee"


def test_un_code_charge_d_ailleurs_prend_la_version_de_son_arbre(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Le défaut vécu : ``PYTHONPATH`` vers un worktree, ou une installation
    éditable rendue à un autre commit. La distribution installée a posé le
    module **ailleurs** : sa version ne dit pas quel code tourne."""
    ailleurs = _Installee(
        tmp_path / "site-packages" / "cinoc" / "app" / "versioning.py"
    )
    assert not _porte_le_code_charge(ailleurs)  # type: ignore[arg-type]
    monkeypatch.setattr(versioning, "distributions", lambda **_: iter((ailleurs,)))
    monkeypatch.setattr(
        versioning, "_version_git", lambda *_a, **_k: "0.1.1.dev7+gabcdef012"
    )
    assert resolve_code_version() == "0.1.1.dev7+gabcdef012"


def test_une_installation_editable_ne_porte_pas_le_code() -> None:
    """``pip install -e`` : le ``RECORD`` liste un chargeur, pas les modules."""
    assert not _porte_le_code_charge(_Fausse("0.1.1.dev918", record="x"))  # type: ignore[arg-type]


def test_la_version_est_celle_des_dependances() -> None:
    """Le verrou des dépendances et le manifeste disent la même version de cinoc."""
    assert (
        versioning.dependencies_lock().get("cinoc", resolve_code_version())
        == resolve_code_version()
    )


_GIT = shutil.which("git")


def _depot(racine: Path) -> None:
    racine.mkdir()
    for args in (
        ("init", "-q"),
        ("config", "user.email", "t@t"),
        ("config", "user.name", "t"),
    ):
        subprocess.run(["git", "-C", str(racine), *args], check=True)
    (racine / "f").write_text("0\n", encoding="utf-8")
    _commit(racine, "a")


def _commit(racine: Path, message: str) -> None:
    subprocess.run(["git", "-C", str(racine), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(racine), "commit", "-qm", message], check=True)


def _noeud(racine: Path) -> str:
    return subprocess.run(
        ["git", "-C", str(racine), "rev-parse", "--short=9", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


@pytest.mark.skipif(_GIT is None, reason="git absent")
def test_version_git_suit_les_regles_de_setuptools_scm(tmp_path: Path) -> None:
    """Mêmes chaînes que ``python -m setuptools_scm`` (vérifié cas par cas à
    l'écriture : sans tag, tag à distance 0 ou 2, préfixe ``v``, arbre modifié,
    fichier non suivi)."""
    racine, jour = tmp_path / "d", date(2026, 12, 23)
    _depot(racine)
    suivante = versioning._version_suivante(FALLBACK_VERSION)
    assert _version_git(racine, jour) == f"{suivante}.dev1+g{_noeud(racine)}"
    (racine / "f").write_text("1\n", encoding="utf-8")
    assert _version_git(racine, jour) == f"{suivante}.dev1+g{_noeud(racine)}.d20261223"
    _commit(racine, "b")
    subprocess.run(["git", "-C", str(racine), "tag", "v1.4.0"], check=True)
    assert _version_git(racine, jour) == "1.4.0"
    (racine / "nonsuivi").write_text("x", encoding="utf-8")
    assert _version_git(racine, jour) == "1.4.0"  # un fichier non suivi ne salit pas
    (racine / "f").write_text("2\n", encoding="utf-8")
    assert _version_git(racine, jour) == f"1.4.1.dev0+g{_noeud(racine)}.d20261223"
    _commit(racine, "c")
    assert _version_git(racine, jour) == f"1.4.1.dev1+g{_noeud(racine)}"


def test_hors_d_un_arbre_git_pas_de_version_git(tmp_path: Path) -> None:
    assert _version_git(tmp_path) is None
