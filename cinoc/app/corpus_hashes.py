"""Les empreintes d'un corpus **lu** (K4, ``CONTRATS.md`` § 2.3 d, e).

Un run lit chaque image et chaque vérité terrain une fois, au début, et en tire
leur SHA-256 : ``DocumentRef.image_sha256`` et ``GroundTruthRef.content_sha256``.
La clé d'une étape en dérive (:mod:`cinoc.app.resume`), jamais d'une relecture du
fichier ; ``RunManifest.corpus`` les publie ; ``CorpusIdentity`` les résume.

Une empreinte **déclarée** par la spec est vérifiée contre les octets quand on les
lit (un écart est refusé avant d'appeler un moteur) ; en ``rescore``, où le corpus
peut avoir disparu, celle d'une **image** est **crue** : c'est ce qui permet de
retrouver les records sans l'image — ni, pour une image distante, sans la
télécharger. Une vérité terrain, elle, se relit toujours : c'est contre elle qu'on note.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Mapping
from pathlib import Path

from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.errors import CinocError

logger = logging.getLogger(__name__)


class CorpusHashError(CinocError):
    """Une empreinte déclarée n'est pas celle des octets, ou manque."""


def file_sha256(path: str | Path) -> str | None:
    """SHA-256 des octets de ``path`` ; ``None`` si le fichier ne se lit pas."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def _checked(what: str, declared: str | None, actual: str | None) -> str | None:
    if declared is not None and actual is not None and declared != actual:
        raise CorpusHashError(
            f"{what} : empreinte déclarée {declared[:12]}… ≠ empreinte des octets "
            f"lus {actual[:12]}… — le fichier n'est pas celui que la spec décrit."
        )
    return actual or declared


def hashed_corpus(
    corpus: CorpusSpec, images: Mapping[str, str], *, read_declared: bool
) -> CorpusSpec:
    """``corpus`` dont chaque image et chaque vérité terrain porte son empreinte.

    ``images`` : le fichier **local** de chaque image à lire (``{id : chemin}`` — la
    copie d'une image distante, ou le fichier lui-même). ``read_declared`` : relire
    aussi l'**image** déjà déclarée, pour la vérifier ; ``False`` (``rescore``) croit
    son empreinte et ne lit que celle qui n'en a pas. Une vérité terrain se relit
    toujours.
    """
    documents = []
    for document in corpus.documents:
        sha = document.image_sha256
        path = images.get(document.id)
        if path is not None and (read_declared or sha is None):
            sha = _checked(
                f"document {document.id!r} : image",
                sha,
                file_sha256(path),
            )
        truths = tuple(
            _hashed_truth(document, t) for t in document.ground_truths
        )
        documents.append(
            document.model_copy(update={"image_sha256": sha, "ground_truths": truths})
        )
    return corpus.model_copy(update={"documents": tuple(documents)})


def _hashed_truth(document: DocumentRef, truth: GroundTruthRef) -> GroundTruthRef:
    # Une vérité terrain est toujours hachée depuis ses octets, ``rescore`` compris
    # (D1b) : c'est contre elle qu'on note. Seule l'**image**, qu'un ``rescore`` ne
    # lit pas, se croit sur déclaration.
    sha = _checked(
        f"document {document.id!r} : vérité terrain {truth.type.value!r}",
        truth.content_sha256,
        file_sha256(truth.uri),
    )
    # Les zones exclues changent la mesure : hachées comme la VT, toujours relues
    # (D-344, F4).
    zones = truth.exclusions_sha256
    if truth.exclusions is not None:
        zones = _checked(
            f"document {document.id!r} : zones exclues de la vérité terrain "
            f"{truth.type.value!r}",
            zones,
            file_sha256(truth.exclusions),
        )
    return truth.model_copy(update={"content_sha256": sha, "exclusions_sha256": zones})


__all__ = ["CorpusHashError", "file_sha256", "hashed_corpus"]
