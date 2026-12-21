"""Pourquoi une analyse manque au rapport d'un run (couche 7, D-441).

Une section sans matière disparaît du rapport : rien ne disait au lecteur si elle
n'avait pas été calculée, si le run ne la demandait pas, ou s'il n'y avait rien à
montrer. Trois raisons, lues dans le ``RunResult`` :

* ``fast`` — le run est en **mode rapide** (le défaut) : l'analyse se calcule sur
  les sorties déjà produites, sans relancer de moteur ;
* ``undeclared`` — elle demande une vue ou une étape que ce run n'a pas ;
* ``empty`` — rien à montrer avec ce corpus et ces chaînes (ou, sur un run qui n'a
  demandé que certaines analyses, celle-ci n'en faisait pas partie).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from cinoc.domain.artifacts import ArtifactType
from cinoc.evaluation.result import RunResult

Absence = Literal["fast", "undeclared", "empty"]

#: Les analyses que tout run calcule, quoi que dise sa spec : leur présence ne dit
#: rien du mode. Toute autre a été demandée.
_ALWAYS = frozenset(
    {
        "comparison",
        "invention_outside_reference",
        "paired_inference",
        "rank_analyses",
        "hipe",
        "segmentation_overlays",
        "segmentation_triage",
    }
)
#: Sections remplies par une analyse du mode détaillé.
_DETAILED = frozenset(
    {
        "word_errors",
        "sign_inventory",
        "error_shares",
        "risk_profile",
        "structured_data",
        "philology",
        "textual_fidelity",
        "lines",
        "economics",
        "diagnostics",
        "taxonomy",
        "calibration",
    }
)
_LAYOUT = frozenset({ArtifactType.LAYOUT, ArtifactType.ALTO_XML})


@dataclass(frozen=True)
class Analysis:
    """Une section du rapport. ``absent`` : pourquoi elle n'y est pas."""

    name: str
    label: str
    absent: Absence | None


def absence_of(name: str, result: RunResult) -> Absence:
    """La raison de l'absence de la section ``name``, déjà constatée."""
    views = result.manifest.view_specs
    if name in {"structure", "segmentation"} and not any(
        v.candidate_types & _LAYOUT and not v.candidate_types - _LAYOUT for v in views
    ):
        return "undeclared"
    if name == "ner" and not any(
        ArtifactType.ENTITIES in v.candidate_types for v in views
    ):
        return "undeclared"
    if name in {"conformity", "ladder"}:
        return "undeclared"
    if name in {"correction", "decisions"} and not _corrects(result):
        return "undeclared"
    needs_detail = name in _DETAILED | {"correction", "ner", "segmentation"}
    return "fast" if needs_detail and not detailed(result) else "empty"


def detailed(result: RunResult) -> bool:
    """Vrai si le run a calculé au moins une analyse du mode détaillé."""
    return any(a.payload.kind not in _ALWAYS for a in result.analyses)


def _corrects(result: RunResult) -> bool:
    """Vrai si une chaîne a une étape qui corrige ce qu'une autre a lu."""
    return any(
        ArtifactType.CORRECTED_TEXT in step.output_types
        or (
            ArtifactType.ALTO_XML in step.input_types
            and ArtifactType.ALTO_XML in step.output_types
        )
        for pipeline in result.manifest.pipeline_specs
        for step in pipeline.steps
    )


__all__ = ["Absence", "Analysis", "absence_of", "detailed"]
