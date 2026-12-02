"""``NATIVE_JSON`` n'est jamais noté (P5f 3).

C'est la réponse brute d'une API ; ce qui se note, c'est sa lecture en texte.
Deux gardes : aucune vue ne peut le déclarer candidat (refus au chargement), et
la règle par défaut de ``scored_step_id`` — l'étape la plus aval qui produit un
type candidat — choisit le texte d'une étape qui publie les deux.
"""

from __future__ import annotations

import pytest

from cinoc.app.recipe_queue import RecipeEntry, plan_recipe_run
from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef
from cinoc.domain.errors import CinocError
from cinoc.domain.evaluation import EvaluationView
from cinoc.evaluation.step_reading import scored_artifact, scored_step_id
from tests.declared_specs import declared_pipeline


def _artifact(kind: ArtifactType, step: str) -> Artifact:
    return Artifact(
        id=f"d:{step}:{kind.value}",
        document_id="d",
        type=kind,
        uri=f"/tmp/{step}.{kind.value}",
        produced_by_step=step,
    )


def test_a_view_cannot_declare_the_native_response_a_candidate() -> None:
    with pytest.raises(CinocError, match="native_json"):
        EvaluationView(
            name="brut",
            candidate_types=frozenset(
                {ArtifactType.RAW_TEXT, ArtifactType.NATIVE_JSON}
            ),
            metric_names=("cer",),
        )


def test_the_text_of_a_remote_step_is_scored_not_its_native_response() -> None:
    view = EvaluationView(
        name="text",
        candidate_types=frozenset({ArtifactType.RAW_TEXT, ArtifactType.CORRECTED_TEXT}),
    )
    by_step = {
        "__initial__": {ArtifactType.IMAGE: _artifact(ArtifactType.IMAGE, "init")},
        "ocr": {
            ArtifactType.RAW_TEXT: _artifact(ArtifactType.RAW_TEXT, "ocr"),
            ArtifactType.NATIVE_JSON: _artifact(ArtifactType.NATIVE_JSON, "ocr"),
        },
        "llm": {
            ArtifactType.CORRECTED_TEXT: _artifact(ArtifactType.CORRECTED_TEXT, "llm"),
            ArtifactType.NATIVE_JSON: _artifact(ArtifactType.NATIVE_JSON, "llm"),
        },
    }
    chaine = declared_pipeline("chaine", ("ocr", "llm"))

    def noted(v: EvaluationView) -> object:
        """L'artefact noté : l'étape que la spec désigne, ses sorties publiées."""
        step = scored_step_id(v, chaine)
        assert step is not None
        return scored_artifact(v, "chaine", by_step[step])

    candidate = noted(view)
    assert candidate is not None and candidate.type is ArtifactType.CORRECTED_TEXT  # type: ignore[attr-defined]
    cible = view.model_copy(update={"target_step": "ocr"})
    amont = noted(cible)
    assert amont is not None and amont.type is ArtifactType.RAW_TEXT  # type: ignore[attr-defined]


def test_no_planned_view_takes_the_native_response(tmp_path: object) -> None:
    corpus = CorpusSpec(
        name="c", documents=(DocumentRef(id="d", image_uri="/tmp/d.png"),)
    )
    spec = plan_recipe_run(
        corpus,
        (
            RecipeEntry(
                recipe="ocr_simple",
                choices={"ocr": "mistral_ocr"},
                params={"ocr": {"model": "m"}},
            ),
            RecipeEntry(
                recipe="vlm_seul",
                choices={"vlm": "openai"},
                params={"vlm": {"model": "m"}},
            ),
        ),
        run_id="r",
    )
    assert spec.evaluation.views
    for view in spec.evaluation.views:
        assert ArtifactType.NATIVE_JSON not in view.candidate_types
