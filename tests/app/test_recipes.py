"""Recettes : des formes nommées, et ce que le chargement refuse.

Une recette est de la **donnée**, au même titre que les profils de normalisation
et les prompts curés : en ajouter une ne demande pas de toucher au code. Ce qui
la rend sûre est ailleurs — elle nomme des **rôles**, et c'est le builder qui
connaît leur signature typée. Une recette ne peut donc pas décrire une spec mal
câblée ; elle peut seulement nommer un rôle qui n'existe pas, ce qui se voit au
chargement.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from cinoc.app.recipes import (
    Recipe,
    RecipeError,
    describe,
    load_recipes,
    plan_from_recipe,
    recipe_by_name,
    roles,
)
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.pipeline import INITIAL_STEP_ID


def _ecrire(tmp_path: Path, contenu: dict) -> Path:
    (tmp_path / f"{contenu['name']}.yaml").write_text(
        yaml.safe_dump(contenu, allow_unicode=True), encoding="utf-8"
    )
    return tmp_path


def _recette(**extra: object) -> dict:
    base = {
        "name": "essai",
        "title": {"fr": "Essai", "en": "Trial"},
        "description": {"fr": "…", "en": "…"},
        "steps": [{"id": "ocr", "role": "ocr"}],
    }
    base.update(extra)
    return base


# --------------------------------------------------------------------------- #
# Les recettes livrées
# --------------------------------------------------------------------------- #


def test_the_shipped_recipes_all_load_and_plan() -> None:
    """Une recette livrée qui ne se planifie pas serait un piège documenté."""
    recettes = load_recipes()
    assert recettes, "aucune recette livrée"
    for recette in recettes:
        spec, kwargs = plan_from_recipe(recette)
        assert spec.steps, f"{recette.name} : spec sans étape"
        assert set(kwargs) == {s.adapter_name for s in spec.steps}


def test_every_shipped_recipe_is_bilingual() -> None:
    """Le titre et la description existent en français et en anglais : une
    recette se choisit sur son intention, qui doit être lisible."""
    for recette in load_recipes():
        for champ in (recette.title, recette.description):
            assert {"fr", "en"} <= set(champ), f"{recette.name} : {champ}"


def test_the_baseline_recipe_is_a_single_step() -> None:
    """``ocr_simple`` est la référence contre laquelle les autres se mesurent :
    si elle se compliquait, il n'y aurait plus de ligne de base."""
    spec, _ = plan_from_recipe(recipe_by_name("ocr_simple"))
    assert len(spec.steps) == 1


def test_the_press_recipe_puts_the_order_before_the_projection() -> None:
    """L'ordre de lecture doit précéder la projection, sinon il ne sert à rien :
    c'est la projection qui le consomme."""
    spec, _ = plan_from_recipe(recipe_by_name("presse_ancienne"))
    kinds = [s.kind for s in spec.steps]
    assert kinds.index("reading_order") < kinds.index("projection")


def test_the_vote_recipe_actually_votes() -> None:
    """Une recette nommée « un vote » doit en contenir un.

    Écrite d'abord sans son étape de fusion, elle décrivait trois OCR dont
    seul le dernier aurait survécu au pool — le nom aurait menti.
    """
    spec, _ = plan_from_recipe(recipe_by_name("vote_trois_moteurs"))
    fusions = [s for s in spec.steps if s.merge_from]
    assert len(fusions) == 1
    assert len(fusions[0].merge_from) == 3


# --------------------------------------------------------------------------- #
# Ce que le rôle garantit
# --------------------------------------------------------------------------- #


def test_types_come_from_the_role_not_from_the_recipe() -> None:
    """Une recette ne déclare aucun type : c'est ce qui la rend incapable de
    décrire une spec mal typée."""
    spec, _ = plan_from_recipe(recipe_by_name("ocr_simple"))
    etape = spec.steps[0]
    assert etape.input_types == roles()["ocr"].entrees
    assert etape.output_types == roles()["ocr"].sorties


def test_a_region_recognizer_gets_fanout_without_saying_so() -> None:
    """Le fan-out vient du rôle : une recette ne peut pas l'oublier."""
    spec, _ = plan_from_recipe(recipe_by_name("presse_ancienne"))
    reco = next(s for s in spec.steps if s.kind == "region_recognizer")
    assert reco.fanout and reco.crop
    assert ArtifactType.IMAGE in reco.input_types


def test_the_steps_after_a_preprocessing_read_the_prepared_page() -> None:
    """Le segmenteur et le lecteur de blocs lisent la page redressée, nommée
    par son étape : sous ``__initial__``, ils recevraient l'original (D-404)."""
    spec, _ = plan_from_recipe(recipe_by_name("presse_ancienne"))
    prep = next(s for s in spec.steps if s.kind == "preprocess")
    assert prep.inputs_from[ArtifactType.IMAGE] == INITIAL_STEP_ID
    for step in spec.steps:
        if step is not prep and ArtifactType.IMAGE in step.input_types:
            assert step.inputs_from[ArtifactType.IMAGE] == prep.id, step.id


def test_a_chain_wires_each_step_to_the_previous_one() -> None:
    spec, _ = plan_from_recipe(recipe_by_name("ocr_puis_llm"))
    correction = spec.steps[1]
    assert correction.inputs_from[ArtifactType.RAW_TEXT] == "ocr"


# --------------------------------------------------------------------------- #
# Ce que le chargement refuse
# --------------------------------------------------------------------------- #


def test_an_unknown_role_is_refused(tmp_path: Path) -> None:
    dossier = _ecrire(tmp_path, _recette(steps=[{"id": "x", "role": "magie"}]))
    with pytest.raises(RecipeError, match="rôle 'magie' inconnu"):
        load_recipes(dossier)


def test_a_repeated_step_id_is_refused(tmp_path: Path) -> None:
    dossier = _ecrire(
        tmp_path,
        _recette(steps=[{"id": "a", "role": "ocr"}, {"id": "a", "role": "ocr"}]),
    )
    with pytest.raises(RecipeError, match="répété"):
        load_recipes(dossier)


def test_a_forward_reference_is_refused(tmp_path: Path) -> None:
    """Une étape ne peut pas venir après une étape qui n'existe pas encore."""
    dossier = _ecrire(
        tmp_path,
        _recette(
            steps=[
                {"id": "a", "role": "ocr"},
                {"id": "b", "role": "correction", "after": "plus_tard"},
            ]
        ),
    )
    with pytest.raises(RecipeError, match="n'est pas déclarée avant"):
        load_recipes(dossier)


def test_after_and_merge_together_are_refused(tmp_path: Path) -> None:
    """Une fusion nomme toutes ses sources : désigner en plus une entrée
    principale n'aurait pas de sens."""
    dossier = _ecrire(
        tmp_path,
        _recette(
            steps=[
                {"id": "a", "role": "ocr"},
                {"id": "b", "role": "ocr"},
                {"id": "f", "role": "vote", "after": "a", "merge": ["a", "b"]},
            ]
        ),
    )
    with pytest.raises(RecipeError, match="`after` et"):
        load_recipes(dossier)


def test_a_choice_for_an_unknown_step_is_refused() -> None:
    """Un choix qui ne s'applique à rien est silencieusement perdu : le dire."""
    with pytest.raises(RecipeError, match="étapes inconnues"):
        plan_from_recipe(recipe_by_name("ocr_simple"), choices={"fantome": "tesseract"})


def test_a_brick_outside_the_role_is_refused() -> None:
    """Choisir un correcteur comme moteur d'OCR produirait une spec absurde."""
    with pytest.raises(RecipeError, match="n'est pas proposé"):
        plan_from_recipe(recipe_by_name("ocr_simple"), choices={"ocr": "openai"})


def test_an_unknown_recipe_lists_the_known_ones() -> None:
    with pytest.raises(RecipeError, match="connues"):
        recipe_by_name("inexistante")


def test_the_title_falls_back_to_french() -> None:
    recette = Recipe.model_validate(_recette(title={"fr": "Essai"}))
    assert describe(recette, "en") == "Essai"


# --------------------------------------------------------------------------- #
# Une spec déposée, liée à un corpus — et la règle qui protège le disque
# --------------------------------------------------------------------------- #


def test_a_submitted_spec_never_keeps_its_own_corpus() -> None:
    """**La décision de sécurité de la tranche, testée là où elle vit.**

    Une spec porte des URI de fichiers. Les accepter d'un client ferait d'un
    lanceur web un lecteur de disque à distance. Le corpus déposé est donc
    écarté **avant** la validation — le résolveur de chemins ne voit jamais une
    URI choisie par le client.

    Ce test est en couche ``app`` et non dans le routeur : un second transport
    qui oublierait la règle ne doit pas pouvoir rouvrir la porte en silence.
    """
    from cinoc.app.recipes import spec_for_corpus
    from cinoc.domain.corpus import CorpusSpec
    from cinoc.domain.documents import DocumentRef

    legitime = CorpusSpec(
        name="depot",
        documents=(DocumentRef(id="ok", image_uri="ok.png", ground_truths=()),),
    )
    depose = yaml.safe_dump(
        {
            "corpus": {
                "name": "vol",
                "documents": [{"id": "x", "image_uri": "/etc/passwd"}],
            },
            "pipelines": [
                {
                    "name": "p",
                    "initial_inputs": ["image"],
                    "steps": [
                        {
                            "id": "ocr",
                            "kind": "ocr",
                            "adapter_name": "precomputed:ocr",
                            "input_types": ["image"],
                            "output_types": ["raw_text"],
                        }
                    ],
                }
            ],
            "evaluation": {"views": []},
        }
    )

    spec = spec_for_corpus(depose, legitime, run_id="r")

    assert spec.corpus.name == "depot"
    assert [d.image_uri for d in spec.corpus.documents] == ["ok.png"]


def test_an_unreadable_spec_is_named_not_swallowed() -> None:
    from cinoc.app.recipes import spec_for_corpus
    from cinoc.domain.corpus import CorpusSpec
    from cinoc.domain.documents import DocumentRef

    corpus = CorpusSpec(
        name="c", documents=(DocumentRef(id="d", image_uri="d.png", ground_truths=()),)
    )
    with pytest.raises(RecipeError, match="illisible"):
        spec_for_corpus("{ pas: du: yaml", corpus, run_id="r")


def test_referenced_kinds_reads_the_adapter_convention() -> None:
    """``<kind>:<label>`` : c'est ce qui permet de garder une spec arbitraire
    sans avoir à la comprendre."""
    from cinoc.app.recipe_queue import RecipeEntry, plan_recipe_run
    from cinoc.app.recipes import referenced_kinds
    from cinoc.domain.corpus import CorpusSpec
    from cinoc.domain.documents import DocumentRef

    corpus = CorpusSpec(
        name="c", documents=(DocumentRef(id="d", image_uri="d.png", ground_truths=()),)
    )
    spec = plan_recipe_run(
        corpus, (RecipeEntry(recipe="presse_ancienne"),), run_id="r"
    )
    assert "preprocess" in referenced_kinds(spec)
    assert "reading_order" in referenced_kinds(spec)


def test_the_evaluation_follows_what_the_pipeline_produces(tmp_path: Path) -> None:
    """Une vue par sortie **notable** : une mise en page se note en structure
    — si le corpus porte de quoi la juger (D-297) ; sinon une vue vide."""
    from cinoc.app.recipe_queue import RecipeEntry, plan_recipe_run
    from cinoc.domain.artifacts import ArtifactType
    from cinoc.domain.corpus import CorpusSpec
    from cinoc.domain.documents import DocumentRef, GroundTruthRef

    (tmp_path / "d.gt.txt").write_text("texte", encoding="utf-8")
    (tmp_path / "d.xml").write_text("<alto/>", encoding="utf-8")
    verites = (
        GroundTruthRef(type=ArtifactType.RAW_TEXT, uri=str(tmp_path / "d.gt.txt")),
        GroundTruthRef(type=ArtifactType.LAYOUT, uri=str(tmp_path / "d.xml")),
    )
    corpus = CorpusSpec(
        name="c",
        documents=(DocumentRef(id="d", image_uri="d.png", ground_truths=verites),),
    )
    texte = plan_recipe_run(corpus, (RecipeEntry(recipe="ocr_simple"),), run_id="r")
    assert [v.name for v in texte.evaluation.views] == ["texte"]

    structure = plan_recipe_run(
        corpus, (RecipeEntry(recipe="presse_ancienne"),), run_id="r"
    )
    assert [v.name for v in structure.evaluation.views] == ["texte", "structure"]


def test_the_catalogue_is_the_same_for_both_transports() -> None:
    """``cinoc list recipes`` et l'API lisent le **même** catalogue : deux
    transports d'une même donnée ne doivent pas la décrire différemment."""
    from cinoc.app.recipe_catalog import recipe_catalog

    catalogue = recipe_catalog("fr")
    assert {c["name"] for c in catalogue} == {r.name for r in load_recipes()}
    une = next(c for c in catalogue if c["name"] == "presse_ancienne")
    assert une["shape"][0] == "preprocess"
    assert une["title"] and une["description"]
