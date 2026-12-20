"""``DocumentRef`` et ``GroundTruthRef``.

Référence à un document du corpus + ses vérités terrain multi-niveaux.
Ne porte pas le contenu : juste les chemins/URIs et les types. Le contenu
est chargé à la demande par les adapters de format.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
)

from cinoc.domain.artifacts import ArtifactType

#: Une empreinte SHA-256 : 64 chiffres hexadécimaux minuscules.
SHA256_PATTERN = r"^[0-9a-f]{64}$"

# Identifiant de document : alphanum + ``_.-/`` (les ``/`` permettent les
# hiérarchies type ``volA/folio_001``). Pas d'espaces, pas de caractères
# de contrôle.
_DOC_ID_RE = re.compile(r"^[A-Za-z0-9_.\-/]+$")


class GroundTruthRef(BaseModel):
    """Pointeur vers une vérité terrain pour un niveau donné.

    Distinct du contenu : on charge le fichier à la demande via l'adapter
    de format approprié.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: ArtifactType
    uri: str = Field(min_length=1, max_length=2048)
    #: ``not_transcribed`` : la vérité terrain est vide **parce que personne ne
    #: l'a saisie** (déclaré par l'importeur, P7) — le document sort des
    #: attendus. ``transcribed`` (défaut) : un fichier vide y est une page
    #: **blanche**, applicable, dont les insertions entrent au micro.
    status: Literal["transcribed", "not_transcribed"] = "transcribed"
    #: SHA-256 des **octets** du fichier, quand elle est connue : posée par le run
    #: au moment où il lit la vérité terrain, ou déclarée par une spec qui la
    #: rejoue sans le corpus (``rescore``). Elle fait l'identité de la vérité
    #: terrain (``CorpusIdentity``, ``ObservationId``).
    content_sha256: str | None = Field(default=None, pattern=SHA256_PATTERN)
    #: Fichier **facultatif** de zones exclues de cette VT (QC segmentation, Q3b,
    #: D-322) : ce que son producteur a laissé de côté sort de la mesure de
    #: structure, des deux côtés. Sérialisé seulement quand il est posé : l'identité
    #: d'un corpus sans zones ne change pas.
    exclusions: str | None = Field(default=None, min_length=1, max_length=2048)
    #: SHA-256 des octets du fichier de zones, posée avec ``content_sha256`` : les
    #: zones changent la mesure, elles entrent donc dans l'identité du corpus et
    #: des observations (D-404, F4). Sérialisée seulement quand elle est posée.
    exclusions_sha256: str | None = Field(default=None, pattern=SHA256_PATTERN)

    @model_serializer(mode="wrap")
    def _omit_absent_exclusions(self, handler: SerializerFunctionWrapHandler) -> Any:
        data = handler(self)
        if isinstance(data, dict):
            if self.exclusions is None:
                data.pop("exclusions", None)
            if self.exclusions_sha256 is None:
                data.pop("exclusions_sha256", None)
        return data


#: Ce qu'une sonde de fidélité vérifie : une coquille de l'imprimé gardée par la
#: vérité terrain, une graphie ancienne, ou autre chose.
ProbeKind = Literal["misprint", "old_spelling", "other"]


class FidelityProbe(BaseModel):
    """Une forme diplomatique **vérifiée sur l'image** que la sortie doit copier.

    ``form`` : la chaîne exacte, telle qu'imprimée et gardée par la vérité terrain
    de ce document (``ponr``, ``donneroit``). ``kind`` : ``misprint`` (coquille de
    l'imprimé), ``old_spelling`` (graphie ancienne), ``other``. ``note`` : libre
    (ce qu'on a vu sur l'image). Choisie **par une personne** : la métrique
    ``rewrite_rate`` ne vaut que ce que valent ces choix. Que la forme figure dans
    la vérité terrain se vérifie au chargement (``app.spec_coherence``).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    form: str = Field(min_length=1, max_length=256)
    kind: ProbeKind
    note: str | None = Field(default=None, min_length=1, max_length=512)

    @field_validator("form")
    @classmethod
    def _form_is_not_blank(cls, v: str) -> str:
        if not v.strip():
            from cinoc.domain.errors import CorpusSpecError

            raise CorpusSpecError("sonde de fidélité : la forme est vide (blancs).")
        return v

    @model_serializer(mode="wrap")
    def _omit_absent_note(self, handler: SerializerFunctionWrapHandler) -> Any:
        data = handler(self)
        if isinstance(data, dict) and self.note is None:
            data.pop("note", None)
        return data


class DocumentRef(BaseModel):
    """Référence immuable à un document du corpus.

    Attributs
    ---------
    id:
        Identifiant unique dans le corpus (nom de fichier sans extension,
        ou chemin relatif ``volA/folio_001``).
    image_uri:
        Chemin vers l'image source. ``None`` pour les documents purement
        textuels.
    image_sha256:
        Empreinte des octets de l'image (voir le champ).
    ground_truths:
        Vérités terrain disponibles, une par niveau (type unique).
    cluster:
        Grappe déclarée par le corpus (un manuscrit, un volume : B3) — l'unité
        de pondération du macro quand ``CorpusSpec.cluster_weighting`` vaut
        ``cluster``. ``None`` : le document est sa propre grappe.
    probes:
        Sondes de fidélité (:class:`FidelityProbe`) : formes diplomatiques vérifiées
        que la métrique ``rewrite_rate`` cherche dans la sortie. Absent du JSON
        quand il n'y en a pas (l'identité d'un corpus sans sonde ne change pas).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1, max_length=256)
    image_uri: str | None = Field(default=None, max_length=2048)
    #: SHA-256 des octets de l'image, quand il est connu : posé par le run, ou
    #: déclaré par une spec qui retrouve ses records sans relire l'image du
    #: corpus (la clé d'une étape en dérive, jamais du fichier).
    image_sha256: str | None = Field(default=None, pattern=SHA256_PATTERN)
    ground_truths: tuple[GroundTruthRef, ...] = Field(default_factory=tuple)
    cluster: str | None = Field(default=None, min_length=1, max_length=256)
    #: Métadonnées libres par document (analogue documentaire de
    #: ``CorpusSpec.metadata``). Clé conventionnelle ``"stratum"`` = strate du
    #: document (genre/période/écriture), si la source la fournit. Optionnel :
    #: les consommateurs (composition, filtres, CER/strate) ne s'affichent que
    #: si présent. Renseigné par les importeurs/corpus, jamais figé.
    metadata: dict[str, str] = Field(default_factory=dict)
    probes: tuple[FidelityProbe, ...] = Field(default_factory=tuple)

    @model_serializer(mode="wrap")
    def _omit_absent_probes(self, handler: SerializerFunctionWrapHandler) -> Any:
        data = handler(self)
        if isinstance(data, dict) and not self.probes:
            data.pop("probes", None)
        return data

    @field_validator("id")
    @classmethod
    def _validate_doc_id(cls, v: str) -> str:
        if not _DOC_ID_RE.match(v):
            from cinoc.domain.errors import CorpusSpecError

            raise CorpusSpecError(
                f"document id invalide : {v!r}. Doit matcher {_DOC_ID_RE.pattern!r}."
            )
        # Défense en profondeur path-traversal : un segment ``..`` ou un
        # chemin absolu permettrait d'écrire hors workspace via la
        # résolution de chemin en aval (``Path(root) / id`` est réinitialisé
        # par un id absolu). Un doc_id légitime est toujours relatif.
        if v.startswith("/") or ".." in v.split("/"):
            from cinoc.domain.errors import CorpusSpecError

            raise CorpusSpecError(
                f"document id non relatif ou avec segment '..' : {v!r}. "
                "Path traversal rejeté."
            )
        return v

    @field_validator("ground_truths")
    @classmethod
    def _validate_unique_gt_types(
        cls, v: tuple[GroundTruthRef, ...],
    ) -> tuple[GroundTruthRef, ...]:
        seen: set[ArtifactType] = set()
        for gt in v:
            if gt.type in seen:
                from cinoc.domain.errors import CorpusSpecError

                raise CorpusSpecError(
                    f"GT dupliquée pour le type {gt.type.value!r}. "
                    "Un document ne peut avoir qu'une seule GT par niveau."
                )
            seen.add(gt.type)
        return v

    def gt_for(self, artifact_type: ArtifactType) -> GroundTruthRef | None:
        """Retourne la GT du niveau demandé, ou ``None``."""
        for gt in self.ground_truths:
            if gt.type == artifact_type:
                return gt
        return None

    @property
    def available_gt_types(self) -> tuple[ArtifactType, ...]:
        """Niveaux de GT disponibles, dans l'ordre d'insertion."""
        return tuple(gt.type for gt in self.ground_truths)


__all__ = [
    "SHA256_PATTERN",
    "DocumentRef",
    "FidelityProbe",
    "GroundTruthRef",
    "ProbeKind",
]
