"""L'identité des observations d'un run (K4, ``CONTRATS.md`` § 2.3 d).

Sortie du runner, séparée pour qu'il reste lisible : chaque score par document
reçoit son ``ObservationId`` — ce qui a été noté (empreinte de la sortie), contre
quoi (empreinte de la vérité terrain **de ce document**), sous quel protocole.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path

from cinoc.domain.artifacts import Artifact
from cinoc.domain.documents import DocumentRef
from cinoc.domain.evaluation import EvaluationView
from cinoc.domain.identity import ObservationId
from cinoc.evaluation.registry import MetricRegistry
from cinoc.evaluation.result import MetricScore
from cinoc.evaluation.scoring import ground_truth_of, metric_of


class ObservationIdentifier:
    """Donne leur ``ObservationId`` aux scores d'un run (``protocol`` : la
    ``ProtocolDefinition.digest`` du run). Chaque fichier lu l'est une fois."""

    def __init__(self, protocol: str, registry: MetricRegistry) -> None:
        self._protocol = protocol
        self._registry = registry
        self._digests: dict[str, str | None] = {}

    def _sha(self, uri: str) -> str | None:
        if uri not in self._digests:
            try:
                data = Path(uri).read_bytes()
            except OSError:
                self._digests[uri] = None
            else:
                self._digests[uri] = hashlib.sha256(data).hexdigest()
        return self._digests[uri]

    def identify(
        self,
        scores: Sequence[MetricScore],
        view: EvaluationView,
        document: DocumentRef,
        candidate: Artifact | None,
    ) -> tuple[MetricScore, ...]:
        """``scores`` avec l'identité de chacun : la sortie notée, la vérité
        terrain **de ce document**, le protocole, la vue et la métrique. Rien noté
        ni attendu → pas d'identité."""
        # Les octets **notés**, jamais une empreinte déclarée : celle-ci ne sert qu'à
        # retrouver un record. Sans fichier lisible, faute de mieux, la déclarée.
        output = None
        if candidate is not None:
            output = (
                self._sha(candidate.uri) if candidate.uri is not None else None
            ) or candidate.content_hash
        identified: list[MetricScore] = []
        for name, score in zip(view.metric_names, scores, strict=True):
            reference_type = metric_of(self._registry, name).input_types[0]
            truth = ground_truth_of(document, view, reference_type)
            truth_sha = zones_sha = None
            if truth is not None:
                truth_sha = self._sha(truth.uri) or truth.content_sha256
                if truth.exclusions is not None:
                    zones_sha = self._sha(truth.exclusions) or truth.exclusions_sha256
            if output is None and truth_sha is None:
                identified.append(score)
                continue
            observation = ObservationId.of(
                output_sha256=output,
                truth_sha256=truth_sha,
                truth_type=None if truth is None else truth.type,
                exclusions_sha256=zones_sha,
                protocol=self._protocol,
                view=view.name,
                metric=name,
            )
            identified.append(score.model_copy(update={"observation_id": observation}))
        return tuple(identified)


__all__ = ["ObservationIdentifier"]
