"""Les modèles servis d'un run de test : dans les records d'étape, non au manifeste.

Le manifeste ne porte plus de ``served_models`` (I7, K3) : ce que le fournisseur
dit avoir servi est publié par étape, dans les lignes d'exécution. Les tests
d'économie, qui posaient l'ancien champ, le posent ici : chaque unité reçoit une
ligne pour l'étape du module concerné, qui porte la consommation de l'unité.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from cinoc.domain.run import RunManifest
from cinoc.domain.usage import ResourceUsage
from cinoc.evaluation.result import DocumentUsage, StepLine


def with_served(
    units: Sequence[DocumentUsage],
    manifest: RunManifest,
    served: Mapping[str, tuple[str, ...]],
) -> tuple[DocumentUsage, ...]:
    """``units`` dont l'étape de chaque module de ``served`` porte ses modèles
    servis (et la consommation de l'unité, pour que le coût reste celui posé)."""
    specs = {spec.name: spec for spec in manifest.pipeline_specs}
    out: list[DocumentUsage] = []
    for unit in units:
        steps = [
            step
            for step in specs[unit.pipeline].steps
            if step.adapter_name in served
        ]
        if not steps:
            out.append(unit)
            continue
        last = steps[-1]
        out.append(
            unit.model_copy(
                update={
                    "steps": tuple(
                        StepLine(
                            step_id=step.id,
                            outcome="ok",
                            usage=unit.usage if step is last else ResourceUsage(),
                            served_models=served[step.adapter_name],
                            reread=False,
                            produced_in=("r", 0),
                        )
                        for step in steps
                    )
                }
            )
        )
    return tuple(out)
