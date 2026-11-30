"""L'empreinte canonique d'un record d'étape (couche 4, K4, D2-bis).

``StepLine.record_sha256`` publie, pour chaque étape d'un run, l'empreinte du record
que le run a **produit ou relu** ; ``seal`` la compare à celle du record qu'il tire du
cache : un cache réécrit depuis (même clé, autre sortie) ne s'archive pas sous un
résultat qu'il ne décrit plus.

Forme canonique (``CONTRATS.md``, « Forme canonique de ``record_sha256`` ») : le
SHA-256 du JSON canonique (clés triées, sans espaces, UTF-8) du **contenu** du record
— ``step_id``, ``lookup_key``, définition (déclarée et calculée), issue, motif,
``step_issues``, ``missing_outputs``, ``line_outcomes``, ``served_models``,
consommation **hors durée**, et les artefacts réduits à leurs couples
``[type, content_hash]`` triés. Sont exclus les champs de **qualification** : durées,
horodatages, référence d'environnement, ``produced_in`` — et le ``message``, texte
libre. Deux runs déterministes donnent la même empreinte ; deux sorties différentes
sous la même clé, deux empreintes.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from cinoc.domain.artifacts import Artifact, compute_content_hash
from cinoc.pipeline.fingerprint import canonical_json
from cinoc.pipeline.types import StepRecord

#: Les champs du record que la forme canonique retient tels quels.
_RETAINED: set[str] = (
    {
        "step_id",
        "lookup_key",
        "definition",
        "outcome",
        "reason",
        "step_issues",
        "missing_outputs",
        "line_outcomes",
        "served_models",
    }
)


def _content_hash(artifact: Artifact) -> str | None:
    """L'empreinte des octets de l'artefact : celle qu'il déclare, sinon celle de son
    fichier local (un record écrit au cache porte toujours la sienne)."""
    if artifact.content_hash is not None:
        return artifact.content_hash
    if artifact.uri is None or "://" in artifact.uri:
        return None
    try:
        return compute_content_hash(Path(artifact.uri).read_bytes())
    except OSError:
        return None


def record_digest(record: StepRecord) -> str:
    """L'empreinte canonique de ``record`` (voir le module)."""
    content: dict[str, Any] = record.model_dump(mode="json", include=_RETAINED)
    content["usage"] = record.usage.model_dump(
        mode="json", exclude={"duration_seconds"}
    )
    content["artifacts"] = sorted(
        [kind.value, _content_hash(artifact)]
        for kind, artifact in record.artifacts.items()
    )
    return hashlib.sha256(canonical_json(content)).hexdigest()


__all__ = ["record_digest"]
