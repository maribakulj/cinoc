"""Le producteur de la vérité terrain, et les chaînes qui l'emploient (couche 3).

Une vérité terrain produite par un modèle avantage ce modèle et sa famille : noter
ses sorties contre elle revient à les noter contre eux-mêmes (pas de circularité,
``PLAN_CONVENTIONS`` § 1.4, comme ``PLAN_QC_SEGMENTATION`` § 1.2). Le corpus déclare
son producteur (``CorpusSpec.transcription.producer``) ; ce module nomme, parmi les
pipelines candidats, ceux qui l'emploient.

**La règle**, volontairement simple : un pipeline emploie le producteur quand le
``name`` ou la ``family`` déclarés (sans casse) sont une **sous-chaîne** du nom de
l'adapter d'une de ses étapes, ou du réglage ``model`` de cette étape (celui des
réglages effectifs du run, sinon des paramètres de l'étape). Un producteur humain
n'en désigne aucun. Une heuristique : elle ne voit ni un alias de modèle ni un
moteur de même famille nommé autrement, et le dit au rapport.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from cinoc.domain.corpus import TranscriptionDeclaration
from cinoc.domain.pipeline import PipelineSpec


class ProducerMatch(BaseModel):
    """Un pipeline dont une étape emploie le producteur de la vérité terrain."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str
    step: str
    #: La déclaration qui a reconnu l'étape (``name`` ou ``family`` du producteur).
    declared: str
    #: Ce où elle a été reconnue : le nom de l'adapter ou le modèle.
    found_in: str


def producer_matches(
    transcription: TranscriptionDeclaration | None,
    pipelines: Sequence[PipelineSpec],
    adapter_kwargs: Mapping[str, Mapping[str, Any]],
) -> tuple[ProducerMatch, ...]:
    """Les pipelines qui emploient le producteur déclaré, un par pipeline (la
    première étape reconnue), dans l'ordre des pipelines. ``()`` sans producteur,
    ou pour un producteur humain."""
    if transcription is None or transcription.producer is None:
        return ()
    producer = transcription.producer
    if producer.kind == "human":
        return ()
    declared = [d for d in (producer.name, producer.family) if d]
    matches: list[ProducerMatch] = []
    for pipeline in pipelines:
        found = _first_match(pipeline, declared, adapter_kwargs)
        if found is not None:
            matches.append(found)
    return tuple(matches)


def _first_match(
    pipeline: PipelineSpec,
    declared: Sequence[str],
    adapter_kwargs: Mapping[str, Mapping[str, Any]],
) -> ProducerMatch | None:
    for step in pipeline.steps:
        model = (adapter_kwargs.get(step.adapter_name) or {}).get("model")
        if model is None:
            model = step.params.get("model")
        for found_in in (step.adapter_name, None if model is None else str(model)):
            if found_in is None:
                continue
            for name in declared:
                if name.casefold() in found_in.casefold():
                    return ProducerMatch(
                        pipeline=pipeline.name,
                        step=step.id,
                        declared=name,
                        found_in=found_in,
                    )
    return None


__all__ = ["ProducerMatch", "producer_matches"]
