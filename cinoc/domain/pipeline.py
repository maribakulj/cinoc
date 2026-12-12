"""``PipelineStep``, ``PipelineSpec``, ``PipelineMode``.

Description purement déclarative d'un DAG de transformation documentaire.
Sérialisable YAML, validable sans instancier les modules concrets.

``PipelineStep`` ne porte qu'un ``adapter_name`` (str) ; le mapping
nom → instance est maintenu par un service applicatif et résolu au moment
de l'exécution, pas de la spec. Bénéfice : le YAML est versionnable
indépendamment de l'environnement Python, et la validation s'exécute sans
instancier aucun module.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.frozen import FrozenDict, frozen_mapping

# Identifiant d'étape : alphanum + ``_-``. Nom court lisible dans les logs
# et le rapport.
_STEP_ID_RE = re.compile(r"^[A-Za-z0-9_\-]+$")

#: Modes canoniques d'un pipeline OCR+LLM (source de vérité unique).
#:
#: - ``text_only`` — l'OCR amont produit un texte, le LLM le corrige sans
#:   voir l'image.
#: - ``text_and_image`` — le VLM corrige le texte en s'appuyant sur l'image.
#: - ``zero_shot`` — pas d'OCR amont ; un VLM transcrit l'image directement.
#: Modes d'une étape LLM/VLM. ``refine`` accepte du texte **déjà corrigé** :
#: c'est ce qui rend une chaîne de correcteurs exprimable — « OCR → correcteur
#: rapide → correcteur lent », le montage le plus courant en production, que
#: rien ne pouvait décrire tant que seul ``RAW_TEXT`` entrait dans un correcteur.
PipelineMode = Literal["text_only", "text_and_image", "zero_shot", "refine"]

#: Sentinel pour ``inputs_from`` désignant les artefacts initiaux fournis
#: au runner (typiquement ``IMAGE``).
INITIAL_STEP_ID = "__initial__"


class PipelineStep(BaseModel):
    """Une étape déclarative dans un DAG de pipeline.

    Attributs
    ---------
    id:
        Identifiant unique dans la pipeline (alphanum + ``_-``).
    kind:
        Catégorie informationnelle (``"ocr"``, ``"segmentation"``,
        ``"post_correction"``…). Label libre en ``snake_case``.
    adapter_name:
        Nom de l'adapter dans le registre runtime. Convention
        ``"<provider>:<engine_or_model>"``.
    params:
        Paramètres passés à l'adapter (chaque adapter valide les siens).
    input_types / output_types:
        Types consommés / produits, validés contre les étapes voisines.
    inputs_from:
        DAG branchant : pour chaque type d'entrée, l'étape source.
        ``"__initial__"`` désigne les entrées initiales du runner. Dict
        vide → version la plus récente de chaque type.
    fanout:
        Si vrai, l'``adapter_name`` (un *reconnaisseur* de région) est exécuté
        **une fois par région** du ``LAYOUT`` d'entrée, et ses sorties sont
        réassemblées en un ``LAYOUT`` rempli (orchestration couche 4). Exige
        ``LAYOUT`` + ``IMAGE`` en entrée et ``LAYOUT`` en sortie.
    fanout_unit:
        L'unité du fan-out : ``"region"`` (défaut) ou ``"line"`` — chaque **ligne**
        localisée du ``LAYOUT`` d'entrée est reconnue seule et son texte regreffé
        dans la structure inchangée (« lignes figées », QC segmentation, D-321).
        Exige ``fanout``. Sérialisée seulement quand elle vaut ``"line"`` : une
        étape par région garde son empreinte, et les archives restent retrouvées.
    crop:
        N'a de sens que sur une étape ``fanout``. Si vrai, chaque bloc est
        **découpé** de l'image (OCR réel par région) ; sinon l'image page entière
        est passée au reconnaisseur avec son ``region_id`` (cas ``precomputed`` :
        la donnée par région est figée, aucun pixel n'est lu). Déclaratif : le
        *planner* sait, selon le reconnaisseur choisi, s'il faut découper.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1, max_length=128)
    kind: str = Field(min_length=1, max_length=64)
    adapter_name: str = Field(min_length=1, max_length=256)
    params: Annotated[
        dict[str, str | int | float | bool], AfterValidator(frozen_mapping)
    ] = Field(default_factory=FrozenDict)
    input_types: tuple[ArtifactType, ...] = Field(default_factory=tuple)
    output_types: tuple[ArtifactType, ...] = Field(default_factory=tuple)
    inputs_from: Annotated[dict[ArtifactType, str], AfterValidator(frozen_mapping)] = (
        Field(default_factory=FrozenDict)
    )
    fanout: bool = False
    fanout_unit: Literal["region", "line"] = "region"
    crop: bool = False
    #: Étape de **fusion** : identifiants des étapes dont les sorties sont
    #: réunies. Le pool étant indexé par type, deux sorties du même type s'y
    #: écrasent — c'est pourquoi une fusion ne peut pas se déclarer par
    #: ``inputs_from``, qui ne nomme qu'une source par type. Nommer les étapes
    #: ici les fait toutes parvenir au module, sans changer le pool ni la
    #: signature des 22 autres briques.
    merge_from: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _check_merge_contract(self) -> PipelineStep:
        if not self.merge_from:
            return self
        from cinoc.domain.errors import CinocError

        if len(self.merge_from) < 2:
            raise CinocError(
                f"step {self.id!r} : merge_from exige au moins deux sources "
                "(fusionner une seule sortie ne fusionne rien)."
            )
        if len(set(self.merge_from)) != len(self.merge_from):
            raise CinocError(
                f"step {self.id!r} : merge_from répète une source "
                f"({list(self.merge_from)}) — le même avis compterait double."
            )
        if len(self.input_types) != 1:
            raise CinocError(
                f"step {self.id!r} : une fusion porte sur **un** type "
                f"(reçu {[t.value for t in self.input_types]})."
            )
        if self.id in self.merge_from:
            raise CinocError(
                f"step {self.id!r} : une étape ne peut pas se fusionner elle-même."
            )
        if self.fanout:
            raise CinocError(
                f"step {self.id!r} : fanout et merge_from s'excluent — l'un "
                "démultiplie une étape par région, l'autre réunit des étapes."
            )
        return self

    @model_serializer(mode="wrap")
    def _omit_default_unit(self, handler: SerializerFunctionWrapHandler) -> Any:
        data = handler(self)
        if isinstance(data, dict) and self.fanout_unit == "region":
            data.pop("fanout_unit", None)
        return data

    @model_validator(mode="after")
    def _check_fanout_contract(self) -> PipelineStep:
        if self.fanout_unit != "region" and not self.fanout:
            from cinoc.domain.errors import CinocError

            raise CinocError(
                f"step {self.id!r} : fanout_unit={self.fanout_unit!r} exige "
                "fanout=True."
            )
        if self.fanout:
            from cinoc.domain.errors import CinocError

            needed = {ArtifactType.LAYOUT, ArtifactType.IMAGE}
            if not needed.issubset(self.input_types):
                raise CinocError(
                    f"step {self.id!r} : fanout=True exige LAYOUT et IMAGE en "
                    f"input_types (reçu {[t.value for t in self.input_types]})."
                )
            if ArtifactType.LAYOUT not in self.output_types:
                raise CinocError(
                    f"step {self.id!r} : fanout=True exige LAYOUT en output_types."
                )
        return self

    @field_validator("id")
    @classmethod
    def _validate_step_id(cls, v: str) -> str:
        if not _STEP_ID_RE.match(v):
            from cinoc.domain.errors import CinocError

            raise CinocError(
                f"step id invalide : {v!r}. Doit matcher {_STEP_ID_RE.pattern!r} "
                "(alphanum + _-)."
            )
        if v == INITIAL_STEP_ID:
            from cinoc.domain.errors import CinocError

            raise CinocError(
                f"step id réservé : {INITIAL_STEP_ID!r} désigne les entrées "
                "initiales du runner."
            )
        return v


class PipelineSpec(BaseModel):
    """DAG déclaratif d'une pipeline composée.

    Sérialisable via ``model_dump()`` + ``yaml.safe_dump``, chargeable via
    ``model_validate(yaml.safe_load(text))``.

    ``steps`` est ordonné par dépendance topologique : si ``s2`` dépend de
    ``s1``, alors ``s1`` apparaît avant ``s2``.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    description: str = ""
    initial_inputs: tuple[ArtifactType, ...] = Field(default_factory=tuple)
    steps: tuple[PipelineStep, ...] = Field(default_factory=tuple)

    def step_by_id(self, step_id: str) -> PipelineStep | None:
        for s in self.steps:
            if s.id == step_id:
                return s
        return None

    def source_step(self, step_id: str, artifact_type: ArtifactType) -> str:
        """L'étape dont ``step_id`` **lit** l'artefact de ce type — l'entrée
        **déclarée** de l'étape, lue sur la spec seule.

        ``inputs_from`` nomme la source quand il le fait, ``INITIAL_STEP_ID``
        compris (les entrées initiales, D-404). Sinon, c'est l'étape **la plus
        récente** qui précède et déclare ce type en sortie — la « dernière
        version du type » que l'exécuteur donne pour un type déclaré —, et à
        défaut les entrées initiales (``INITIAL_STEP_ID``). C'est ce que
        l'évaluation lit pour savoir ce qu'une étape a consommé (le « avant »
        d'une correction), sans jamais passer par le pool d'un pipeline.
        """
        step = self.step_by_id(step_id)
        if step is None:
            raise KeyError(step_id)
        named = step.inputs_from.get(artifact_type)
        if named is not None:
            return named
        for earlier in reversed(self.steps[: self.steps.index(step)]):
            if artifact_type in earlier.output_types:
                return earlier.id
        return INITIAL_STEP_ID


__all__ = ["PipelineMode", "PipelineSpec", "PipelineStep", "INITIAL_STEP_ID"]
