"""Ce qu'un index range est ce que le run a noté (couche 6, D-418).

La re-notation doit porter sur les mêmes octets — sortie et vérité terrain — sous les
mêmes choix de protocole. Chaque ``ObservationId`` publié se recalcule donc avec le
protocole **publié**, comme au scellement d'une archive
(:func:`~cinoc.app.archive_observations.check_observations`).

Comparer les identités des deux runs refuserait tout run d'une version antérieure de
Cinoc : l'empreinte d'un protocole couvre aussi le code qui note. Ce que ce code
change se voit aux comptes, que l'index compare unité par unité.
"""

from __future__ import annotations

from typing import Any

from cinoc.app.archive_check import ArchiveError
from cinoc.app.archive_observations import check_observations
from cinoc.app.metric_registry import metric_registry_for
from cinoc.app.orchestrator import ArtifactSink, PipelineOutputs
from cinoc.domain.errors import CinocError
from cinoc.domain.run import RunManifest
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.protocol import ProtocolDefinition
from cinoc.evaluation.result import RunResult

#: Ce qu'une personne choisit dans un protocole ; le reste décrit le code.
_CHOICES = ("views", "failure_policy", "profiles", "archaic_list")

_ADVICE = "Re-notez le run, puis indexez le nouveau résultat."


class IndexIdentityError(CinocError):
    """La re-notation ne porte pas sur ce que le run a noté."""


def same_observations(published: RunResult, spec: RunSpec) -> ArtifactSink:
    """Le puits d'une re-notation qui refuse d'autres octets ou d'autres choix de
    protocole que ceux de ``published``, avant de rien noter."""

    def check(outputs: PipelineOutputs, manifest: RunManifest) -> None:
        was = published.manifest.protocol or {}
        now = ProtocolDefinition.of(
            spec.evaluation, metric_registry_for(spec), manifest.metadata
        ).model_dump(mode="json")
        if changed := [k for k in _CHOICES if was.get(k) != now.get(k)]:
            raise IndexIdentityError(
                f"le protocole de la spec n'est pas celui du run ({', '.join(changed)})"
                f" : l'index contredirait le banc. {_ADVICE}"
            )
        known = {document.id for document in spec.corpus.documents}
        if missing := {d.document_id for d in published.documents} - known:
            raise IndexIdentityError(
                f"document {min(missing)!r} du run absent de la spec : ce n'est pas "
                "la spec de ce run."
            )
        by_unit: dict[tuple[str, str], Any] = {
            (pipeline, document): steps
            for pipeline, documents in outputs.items()
            for document, steps in documents.items()
        }
        try:
            check_observations(published, spec, by_unit)
        except ArchiveError as exc:
            raise IndexIdentityError(
                "la re-notation ne retrouve pas ce que le run a noté (vérité terrain "
                f"ou sortie changées depuis) : l'index contredirait le banc. {_ADVICE} "
                f"[{exc}]"
            ) from exc

    return check


def published_repetition(published: RunResult) -> int:
    """La répétition dont ``published`` publie les étapes (``produced_in``) : celle
    que la re-notation doit relire — chaque répétition a ses clés au cache, et
    ``--repeat`` publie la dernière (D-426). Un run sans étape est la répétition 0 ;
    un run qui en mêlerait plusieurs n'en publie aucune que l'index puisse relire."""
    seen = {
        step.produced_in[1]
        for usage in published.usage
        for step in usage.steps
    }
    if len(seen) > 1:
        raise IndexIdentityError(
            f"le run mêle les répétitions {sorted(seen)} : aucune ne se relit seule."
        )
    return seen.pop() if seen else 0


__all__ = ["IndexIdentityError", "published_repetition", "same_observations"]
