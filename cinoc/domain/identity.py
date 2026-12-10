"""Empreintes d'identité du corpus et de l'observation (K4, ``CONTRATS.md`` § 2.3 d).

Deux identités **séparées** (P12), et ni l'une ni l'autre ne dépend de la machine :

- :class:`CorpusIdentity` ``= H(liste triée de (id, sha256 de l'image, {type : sha256
  de la vérité terrain}))`` — un octet changé d'une image ou d'une vérité terrain
  la change ;
- :class:`ObservationId` ``= H(sha256 de la sortie notée, sha256 de la vérité
  terrain DE CE document, définition du protocole, vue, métrique)`` — corriger la
  vérité terrain d'un autre document ne la change pas. La vue et la métrique y
  entrent : sans elles, deux métriques d'un même document, sous un même
  protocole, auraient le même identifiant.

Ce sont des types purs (couche 1) : la définition du protocole, qu'``ObservationId``
cite, se calcule en couche ``evaluation`` ; ici elle n'est qu'une chaîne.
"""

from __future__ import annotations

import hashlib
import re
from typing import Self

from pydantic import ConfigDict, RootModel, field_validator

from cinoc.domain.artifacts import ArtifactType, native_json_bytes
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import SHA256_PATTERN
from cinoc.domain.errors import CorpusSpecError

_SHA256 = re.compile(SHA256_PATTERN)


def _digest(payload: object) -> str:
    return hashlib.sha256(native_json_bytes(payload)).hexdigest()


class _Fingerprint(RootModel[str]):
    """Une empreinte SHA-256 en hexadécimal ; se sérialise comme la chaîne."""

    model_config = ConfigDict(frozen=True)

    @field_validator("root")
    @classmethod
    def _is_sha256(cls, value: str) -> str:
        if _SHA256.match(value) is None:
            raise ValueError(f"empreinte SHA-256 attendue (64 hex) : {value!r}")
        return value

    def __str__(self) -> str:
        return self.root


class CorpusIdentity(_Fingerprint):
    """L'identité d'un corpus : ce que disent ses octets, pas où ils sont."""

    @classmethod
    def of(cls, corpus: CorpusSpec) -> Self:
        """``H`` des ``(id, sha256 de l'image, {type : sha256})`` triés par id.

        Chaque empreinte doit être connue : un corpus dont un fichier n'a pas été
        lu n'a pas d'identité (``CorpusSpecError``)."""
        rows = []
        for document in sorted(corpus.documents, key=lambda d: d.id):
            if document.image_uri is not None and document.image_sha256 is None:
                raise CorpusSpecError(
                    f"document {document.id!r} : image sans empreinte (SHA-256) — "
                    "l'identité du corpus se calcule sur des octets lus."
                )
            truths: dict[str, str] = {}
            for truth in sorted(document.ground_truths, key=lambda t: t.type.value):
                if truth.content_sha256 is None:
                    raise CorpusSpecError(
                        f"document {document.id!r} : vérité terrain "
                        f"{truth.type.value!r} sans empreinte (SHA-256)."
                    )
                truths[truth.type.value] = truth.content_sha256
                # Les zones exclues n'entrent que si elles sont déclarées : un
                # corpus sans zones garde son identité (D-404, F4).
                if truth.exclusions is not None:
                    if truth.exclusions_sha256 is None:
                        raise CorpusSpecError(
                            f"document {document.id!r} : zones exclues de la "
                            f"vérité terrain {truth.type.value!r} sans empreinte."
                        )
                    truths[f"{truth.type.value}#exclusions"] = truth.exclusions_sha256
            rows.append([document.id, document.image_sha256, truths])
        return cls(_digest(rows))


class ObservationId(_Fingerprint):
    """L'identité d'une observation (document × vue × métrique)."""

    @classmethod
    def of(
        cls,
        *,
        output_sha256: str | None,
        truth_sha256: str | None,
        protocol: str,
        view: str,
        metric: str,
        truth_type: ArtifactType | None = None,
        exclusions_sha256: str | None = None,
    ) -> Self:
        """``H(sortie notée, vérité terrain de ce document, protocole, vue,
        métrique)``. Une empreinte absente (rien noté, rien à comparer) y entre
        comme ``None`` : l'identité dit alors qu'il n'y avait pas de sortie.
        ``exclusions_sha256`` : les zones exclues de la VT, quand elle en déclare
        — ajoutées en fin seulement alors, pour que l'identité d'une observation
        sans zones ne change pas (D-404, F4)."""
        parts: list[str | None] = [
            output_sha256,
            truth_sha256,
            truth_type.value if truth_type is not None else None,
            protocol,
            view,
            metric,
        ]
        if exclusions_sha256 is not None:
            parts.append(exclusions_sha256)
        return cls(_digest(parts))


__all__ = ["CorpusIdentity", "ObservationId"]
