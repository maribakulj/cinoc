"""``CorpusSpec`` — description immuable et déclarative d'un corpus.

Construit par un adapter de corpus, consommé par les services
applicatifs et le pipeline. Minimaliste : il décrit la structure (liste
de documents + métadonnées). Le chargement, le parsing et la détection
des patterns de nommage GT vivent ailleurs.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Self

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

from cinoc.domain.documents import DocumentRef
from cinoc.domain.frozen import FrozenDict, frozen_mapping

#: Niveaux de transcription de la vérité terrain (règles de VT d'OCR-D) ; ``other``
#: pour une règle qui n'est pas l'une des trois.
TranscriptionLevel = Literal["ocrd-1", "ocrd-2", "ocrd-3", "other"]


class ProducerDeclaration(BaseModel):
    """Qui a produit la vérité terrain : une personne, un OCR ou un modèle.

    ``name`` (et ``family``, la famille du modèle : ``mistral``) se comparent, sans
    casse et par sous-chaîne, au nom de l'adapter et au modèle de chaque étape d'un
    pipeline candidat (``cinoc.evaluation.producer``). Trois caractères au moins :
    une sous-chaîne plus courte désignerait n'importe quel moteur.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["human", "ocr", "model"]
    name: str = Field(min_length=3, max_length=128)
    family: str | None = Field(default=None, min_length=3, max_length=128)


class TranscriptionDeclaration(BaseModel):
    """Ce que la vérité terrain déclare d'elle-même (K3b, D-450).

    ``level`` : le niveau de transcription (OCR-D). ``conventions`` : pour une
    convention de ``formats/text/conventions.yaml``, la forme que la VT emploie
    (une de ses ``forms`` ou sa forme canonique). ``no_space_before`` : les signes
    (``;:!?``) devant lesquels la VT ne met jamais d'espace. L'inventaire des signes
    confronte ces déclarations aux données. ``producer`` : qui l'a produite ; cinoc
    avertit quand une chaîne candidate l'emploie. Les identifiants et les formes
    sont vérifiés au chargement de la spec (``app.spec_coherence``).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    level: TranscriptionLevel | None = None
    conventions: Annotated[dict[str, str], AfterValidator(frozen_mapping)] = Field(
        default_factory=FrozenDict
    )
    no_space_before: str = Field(default="", max_length=16)
    producer: ProducerDeclaration | None = None


class CorpusSpec(BaseModel):
    """Description immuable d'un corpus à benchmarker.

    Ne contient pas la racine du filesystem : les URIs des documents sont
    résolubles sans contexte, ce qui permet à un service de réécrire les
    chemins (sandbox, cache) sans muter le ``CorpusSpec``.

    Attributs
    ---------
    name:
        Nom court (rapports, cache, logs).
    documents:
        Liste ordonnée des ``DocumentRef`` ; ids uniques.
    metadata:
        Dictionnaire libre de contexte (``language``, ``period``,
        ``source``…). Pas de validation stricte sur les clés.
    target_population:
        Ce que l'échantillon de documents (ou de grappes) représente (B3) —
        publié avec chaque agrégat. ``None`` : non déclaré.
    transcription:
        Ce que la vérité terrain déclare d'elle-même (niveau, conventions,
        producteur : :class:`TranscriptionDeclaration`). ``None`` : non déclaré,
        et le champ est absent du JSON (un corpus sans déclaration garde son
        empreinte).
    cluster_weighting:
        Pondération du macro : ``document`` (moyenne par document, défaut) ou
        ``cluster`` (moyenne des moyennes par grappe ; un document sans grappe
        est sa propre grappe). Le micro, ratio de sommes, n'en dépend pas.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    documents: tuple[DocumentRef, ...] = Field(default_factory=tuple)
    metadata: dict[str, str] = Field(default_factory=dict)
    target_population: str | None = Field(default=None, min_length=1, max_length=512)
    cluster_weighting: Literal["document", "cluster"] = "document"
    transcription: TranscriptionDeclaration | None = None

    @model_serializer(mode="wrap")
    def _omit_undeclared_transcription(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.transcription is None:
            data.pop("transcription", None)
        return data

    @model_validator(mode="after")
    def _weighting_needs_clusters(self) -> Self:
        if self.cluster_weighting == "cluster" and not any(
            doc.cluster is not None for doc in self.documents
        ):
            from cinoc.domain.errors import CorpusSpecError

            raise CorpusSpecError(
                "pondération par grappe déclarée, mais aucun document ne porte "
                "de grappe (``DocumentRef.cluster``)."
            )
        return self

    @field_validator("documents")
    @classmethod
    def _validate_unique_doc_ids(
        cls, v: tuple[DocumentRef, ...],
    ) -> tuple[DocumentRef, ...]:
        seen: set[str] = set()
        for doc in v:
            if doc.id in seen:
                from cinoc.domain.errors import CorpusSpecError

                raise CorpusSpecError(
                    f"document id dupliqué : {doc.id!r}. Les id de DocumentRef "
                    "doivent être uniques au sein d'un CorpusSpec."
                )
            seen.add(doc.id)
        return v

    def __len__(self) -> int:
        return len(self.documents)

    def doc_by_id(self, doc_id: str) -> DocumentRef | None:
        """Retourne le ``DocumentRef`` correspondant ou ``None``."""
        for doc in self.documents:
            if doc.id == doc_id:
                return doc
        return None


__all__ = [
    "CorpusSpec",
    "ProducerDeclaration",
    "TranscriptionDeclaration",
    "TranscriptionLevel",
]
