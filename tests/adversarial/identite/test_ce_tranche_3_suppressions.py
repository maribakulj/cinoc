"""Tranche 3 · ce que la tranche supprime (§ 2.3 e, tableau « Supprime »).

``_rebased``, ``_store_image``, ``binaries.json``, le rôle d'archive du
``ResumeStore``, le téléchargement hors ligne, la clé qui lit l'image du corpus,
``RECORD`` comme preuve.

Des gardes de **forme** (inspection du code par l'AST : le symbole existe-t-il
encore ?) pour ce qui est un symbole, et de **comportement** pour ce qui est une
conduite (le cache écrit-il encore ``binaries.json`` ? un run hors ligne télécharge-t-il
encore ? la clé relit-elle l'image du corpus ?). Un symbole qui change de nom sans
changer de rôle ne passe pas ces tests — c'est le rôle qu'ils gardent.

Non écrit, et remonté : « ``RECORD`` comme preuve ». Dans le code actuel,
``RECORD`` (le manifeste d'une installation, PEP 376) ne sert qu'à **reconnaître**
la distribution ``cinoc`` installée (``app.versioning._est_installee``), pas à
prouver un contenu ; le contrat ne dit pas ce qu'il remplace ni si cette
reconnaissance doit disparaître.
"""

from __future__ import annotations

import ast
import socket
from collections.abc import Iterator
from pathlib import Path

import pytest

import cinoc
from cinoc.domain.documents import DocumentRef
from tests.adversarial._contrat import ContratNonImplemente
from tests.adversarial.identite._identite import (
    canon,
    lancer,
    monter_campagne,
    sha,
)

pytestmark = pytest.mark.tranche("3")

RACINE = Path(next(iter(cinoc.__path__))).resolve()


def _noms() -> Iterator[tuple[str, str, int]]:
    """Tout nom défini ou lu dans ``cinoc`` : ``(nom, fichier, ligne)``."""
    for chemin in sorted(RACINE.rglob("*.py")):
        arbre = ast.parse(chemin.read_text("utf-8"), filename=str(chemin))
        ou = str(chemin.relative_to(RACINE.parent))
        for noeud in ast.walk(arbre):
            for nom in (
                getattr(noeud, "id", None),
                getattr(noeud, "attr", None),
                getattr(noeud, "name", None),
                getattr(noeud, "arg", None),
            ):
                if isinstance(nom, str):
                    yield nom, ou, getattr(noeud, "lineno", 0)
            if isinstance(noeud, ast.Constant) and isinstance(noeud.value, str):
                if noeud.value == "binaries.json":
                    yield "binaries.json", ou, noeud.lineno


def test_supprime__les_symboles_de_l_ancien_cache_qui_faisait_archive() -> None:
    """§ 2.3 e « Supprime » : ``_rebased``, ``_store_image`` (l'archive rangeait les
    images du corpus et rattachait ses fichiers à l'endroit où elle se trouvait),
    ``binaries.json`` et ce qui le lit et l'écrit (``recorded_binaries``,
    ``record_binaries``) : les binaires sont de la **validation**, enregistrés dans le
    record de chaque étape, pas dans un fichier d'archive."""
    interdits = {
        "_rebased",
        "_store_image",
        "binaries.json",
        "_BINARIES",
        "recorded_binaries",
        "record_binaries",
    }
    restes = sorted(
        {f"{nom} ({ou}:{ligne})" for nom, ou, ligne in _noms() if nom in interdits}
    )
    assert not restes, f"symboles de l'ancien cache-archive qui survivent : {restes}"


def test_supprime__le_cache_n_ecrit_plus_binaries_json(tmp_path: Path) -> None:
    """§ 2.3 e « Supprime » ``binaries.json`` : un run avec un cache ne dépose pas
    ce fichier (conduite : le symbole a pu changer de nom, pas le fichier)."""
    campagne = monter_campagne(tmp_path / "campagne")
    ecrits = sorted(
        str(p.relative_to(campagne.cache))
        for p in campagne.cache.rglob("*")
        if p.is_file() and "binaries" in p.name
    )
    assert not ecrits, f"le cache écrit encore {ecrits}"


def test_supprime__le_cache_n_est_plus_l_archive_du_run(tmp_path: Path) -> None:
    """§ 2.3 e « Supprime » : « rôle d'archive du ``ResumeStore`` ». Le manifeste d'un
    run ne désigne plus le dossier du cache comme **archive** : le champ
    ``artifacts_dir`` est retiré (le cache est mutable et jetable, l'archive est un sac
    scellé — deux objets). Inversion prescrite par CONTRATS.md (« Après
    l'implémentation de la tranche 3 ») : la lecture du champ devient la vérification
    de son absence."""
    campagne = monter_campagne(tmp_path / "campagne")
    manifeste = campagne.resultat.manifest
    assert "artifacts_dir" not in type(manifeste).model_fields, (
        "RunManifest.artifacts_dir existe encore : le cache n'est pas l'archive du run"
    )
    assert "artifacts_dir" not in manifeste.model_dump(mode="json")


def _avec_empreintes(
    documents: tuple[DocumentRef, ...], octets: dict[str, bytes]
) -> tuple[DocumentRef, ...]:
    if "image_sha256" not in DocumentRef.model_fields:
        raise ContratNonImplemente(
            "DocumentRef.image_sha256 absent "
            "(CONTRATS.md § 2.3 e : « empreintes en domain »)"
        )
    return tuple(
        d.model_copy(update={"image_sha256": sha(octets[d.id])}) for d in documents
    )


def test_supprime__la_cle_ne_lit_plus_l_image_du_corpus(tmp_path: Path) -> None:
    """§ 2.3 e « Supprime » : « clé lisant l'image du corpus » ; § 2.2, précisions de la
    tranche 2 : « la tranche 3 retire seulement la lecture du fichier du corpus au
    moment du calcul de la clé ». La clé vient de ``DocumentRef.image_sha256``. Le run
    est ré-évalué (``rescore``) alors que les **images du corpus ont été supprimées**
    (les vérités terrain restent) : les records se retrouvent par l'empreinte
    déclarée."""
    campagne = monter_campagne(tmp_path / "campagne")
    images = {
        d.id: Path(str(d.image_uri)).read_bytes()
        for d in campagne.spec.corpus.documents
    }
    documents = _avec_empreintes(campagne.spec.corpus.documents, images)
    for document in campagne.spec.corpus.documents:
        Path(str(document.image_uri)).unlink()
    spec = campagne.spec.model_copy(
        update={
            "corpus": campagne.spec.corpus.model_copy(update={"documents": documents})
        }
    )
    relu = lancer(spec, campagne.briques, cache=campagne.cache, mode="rescore")
    assert canon(relu.model_dump(mode="json")["documents"]) == canon(
        campagne.donnees["documents"]
    ), "la réévaluation sans image du corpus ne rend pas les mêmes observations"


@pytest.fixture
def reseau_coupe(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Toute tentative de résolution ou de connexion est notée et refusée."""
    tentatives: list[str] = []

    def refuse(*args: object, **_kwargs: object) -> None:
        tentatives.append(str(args[:2]))
        raise OSError("réseau coupé par le test")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    return tentatives


def test_supprime__aucun_telechargement_hors_ligne(
    tmp_path: Path, reseau_coupe: list[str]
) -> None:
    """§ 2.3 e « Supprime » : « téléchargement hors ligne » (``a7_relecture_offline_
    image_distante__aucun_telechargement``). Une relecture ne télécharge **rien** : les
    images distantes du corpus ne sont ni résolues ni jointes, leur empreinte déclarée
    suffit à retrouver les records. Le même corpus, dont les images sont maintenant des
    URL, est ré-évalué sans qu'aucune connexion ne soit tentée."""
    campagne = monter_campagne(tmp_path / "campagne")
    images = {
        d.id: Path(str(d.image_uri)).read_bytes()
        for d in campagne.spec.corpus.documents
    }
    distants = tuple(
        d.model_copy(update={"image_uri": f"https://images.exemple.invalid/{d.id}.png"})
        for d in _avec_empreintes(campagne.spec.corpus.documents, images)
    )
    spec = campagne.spec.model_copy(
        update={
            "corpus": campagne.spec.corpus.model_copy(update={"documents": distants})
        }
    )
    relu = lancer(spec, campagne.briques, cache=campagne.cache, mode="rescore")
    assert not reseau_coupe, f"une relecture a tenté le réseau : {reseau_coupe[:3]}"
    assert all(ligne.outcome == "ok" for ligne in relu.usage), (
        "une unité relue n'est pas « ok » alors que son image distante n'a pas à "
        "être lue"
    )
