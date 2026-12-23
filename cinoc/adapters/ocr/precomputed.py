"""``PrecomputedTextAdapter`` — rejoue un texte OCR pré-calculé depuis le disque.

Module à **zéro dépendance et zéro réseau** : il lit ``<stem>.<source_label>.txt``
à côté de l'image et renvoie un ``RAW_TEXT``. Brique du *starter pack* — il fait
tourner le squelette ambulant (``cinoc demo``) et les tests déterministes sans
moteur réel. Implémente le ``Module`` Protocol (couche 4) **directement**.

**Ou une ligne d'un fichier par chaîne : ``<label>.jsonl``.** Un lecteur lancé
ailleurs (GPU, API, script) écrit naturellement une ligne ``{"id": …, "text": …}``
par document ; le faire entrer imposait d'éclater cette sortie en autant de
``.txt`` (vécu : 5 100 petits fichiers pour 850 lignes et six lecteurs, sur un
partage réseau). La brique lit donc aussi ``<label>.jsonl`` dans le dossier de
l'image et y cherche l'``id`` du document. Aucun réglage nouveau : même
convention de nommage que les ``.txt`` (à côté des images, nommé par le label),
donc aucun chemin libre à valider, et rien à offrir sur la page web (dont l'import
de corpus ne porte pas de ``.jsonl``).

**Une seule source par document.** Le ``.txt`` du document, ou sa ligne du
``.jsonl`` — jamais les deux : si les deux existent, l'unité est refusée et le
message nomme les deux fichiers, plutôt que d'en préférer un en silence.

**Les archives d'avant restent retrouvées.** Le ``.txt`` est déclaré à la reprise
(``unit_inputs``) comme avant, et le ``.jsonl`` **seulement s'il existe** : sans
``.jsonl``, la clé d'unité et l'empreinte (version ``1.0`` inchangée) sont celles
d'avant, et une archive se re-note hors ligne. Le ``.jsonl`` qui apparaît,
disparaît ou change fait relire l'unité ; changer une ligne fait relire toutes
les unités de ce label, ce qui ne coûte rien ici.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import ClassVar

from cinoc.adapters._workspace import workspace_artifact_path
from cinoc.domain.artifacts import Artifact, ArtifactType, compute_content_hash
from cinoc.domain.documents import DocumentRef
from cinoc.domain.errors import AdapterStepError
from cinoc.pipeline.params import Param
from cinoc.pipeline.protocols import ParamValue
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import RunContext, StepOutput

#: Sortie inchangée pour les mêmes entrées : les archives d'avant restent valides.
_VERSION = "1.0"


@lru_cache(maxsize=16)
def _jsonl_texts(path: Path, mtime_ns: int, size: int) -> dict[str, str]:
    """``{id: text}`` de ``path``, lu une fois par état du fichier (date, taille).

    Refuse ce qui rendrait la lecture ambiguë : une ligne qui n'est pas un objet
    JSON à ``id`` et ``text`` chaînes, ou un ``id`` répété. Les lignes vides
    sont permises (une fin de fichier).
    """
    del mtime_ns, size  # dans la clé du cache seulement : un fichier réécrit est relu
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise AdapterStepError(f"{path.name!r} n'est pas en UTF-8 : {exc}") from exc
    texts: dict[str, str] = {}
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise AdapterStepError(
                f"{path.name!r}, ligne {number} : JSON invalide ({exc.msg})."
            ) from exc
        if (
            not isinstance(record, dict)
            or not isinstance(record.get("id"), str)
            or not isinstance(record.get("text"), str)
        ):
            raise AdapterStepError(
                f'{path.name!r}, ligne {number} : objet {{"id": …, "text": …}} '
                "attendu, deux chaînes."
            )
        if record["id"] in texts:
            raise AdapterStepError(
                f"{path.name!r}, ligne {number} : id {record['id']!r} répété."
            )
        texts[record["id"]] = record["text"]
    return texts


class PrecomputedTextAdapter:
    """Lit un texte OCR pré-calculé près de l'image : ``<stem>.<label>.txt``, ou
    la ligne du document dans ``<label>.jsonl``."""

    #: Réglages acceptés (``pipeline.params``) : tout autre est refusé, nommé.
    PARAMS: ClassVar[tuple[Param, ...]] = (
        Param("source_label", "str", "Source pré-calculée (<doc>.<source>.txt)",
              "Precomputed source (<doc>.<source>.txt)", required=True),
    )

    def __init__(self, *, source_label: str) -> None:
        if not source_label or not all(
            c.isalnum() or c in "_-" for c in source_label
        ):
            raise AdapterStepError(
                f"PrecomputedTextAdapter : source_label invalide "
                f"{source_label!r} (alphanumérique + _ - uniquement)."
            )
        self._label = source_label

    @property
    def name(self) -> str:
        return f"precomputed:{self._label}"

    @property
    def version(self) -> str:
        return _VERSION

    @property
    def input_types(self) -> frozenset[ArtifactType]:
        return frozenset({ArtifactType.IMAGE})

    @property
    def output_types(self) -> frozenset[ArtifactType]:
        return frozenset({ArtifactType.RAW_TEXT})

    def _text_path(self, image_path: Path) -> Path:
        return image_path.parent / f"{image_path.stem}.{self._label}.txt"

    def _jsonl_path(self, image_path: Path) -> Path:
        return image_path.parent / f"{self._label}.jsonl"

    def unit_inputs(self, document: DocumentRef) -> tuple[Path, ...]:
        """Les fichiers lus pour ``document`` (hook de reprise, facultatif).

        La sortie ne dépend pas de l'image mais de ces fichiers : sans cette
        déclaration, la clé d'unité ne hachait que l'image, et un texte corrigé
        sous la même image était resservi périmé par l'archive. Le ``.txt``, présent
        ou non (haché « absent ») ; le ``.jsonl`` du label s'il existe — le
        déclarer absent changerait la clé de toute archive d'avant, qui ne serait
        plus retrouvée ; qu'il apparaisse change la clé, donc fait relire.
        """
        if document.image_uri is None:
            return ()
        image_path = Path(document.image_uri)
        jsonl = self._jsonl_path(image_path)
        return (self._text_path(image_path), *((jsonl,) if jsonl.is_file() else ()))

    def execute(
        self,
        inputs: dict[ArtifactType, Artifact],
        params: dict[str, ParamValue],
        context: RunContext,
        control: RunControl,
    ) -> StepOutput:
        control.raise_if_cancelled()
        image = inputs.get(ArtifactType.IMAGE)
        if image is None or image.uri is None:
            raise AdapterStepError(
                f"{self.name} : artefact IMAGE manquant ou sans URI."
            )
        image_path = Path(image.uri)
        text_path = self._text_path(image_path)
        jsonl_text = self._jsonl_text(self._jsonl_path(image_path), context)
        if text_path.is_file() and jsonl_text is not None:
            raise AdapterStepError(
                f"{self.name} : deux sources pour {context.document_id!r} — "
                f"{text_path.name!r} et sa ligne de {self._label}.jsonl ; "
                "gardez-en une."
            )
        if jsonl_text is not None:
            return self._from_jsonl(jsonl_text, context)
        if not text_path.is_file():
            raise AdapterStepError(
                f"{self.name} : texte pré-calculé introuvable — "
                f"{text_path.name!r} attendu près de {image_path.name!r}, "
                f"ou une ligne d'id {context.document_id!r} dans "
                f"{self._label}.jsonl."
            )
        data = text_path.read_bytes()
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AdapterStepError(
                f"{self.name} : {text_path.name!r} n'est pas en UTF-8 : {exc}"
            ) from exc
        return StepOutput(
            artifacts={
                ArtifactType.RAW_TEXT: Artifact(
                    id=f"{context.document_id}:{self.name}:raw_text",
                    document_id=context.document_id,
                    type=ArtifactType.RAW_TEXT,
                    uri=str(text_path),
                    content_hash=compute_content_hash(data),
                )
            }
        )

    def _jsonl_text(self, path: Path, context: RunContext) -> str | None:
        """Le texte du document dans ``path`` ; ``None`` s'il n'y est pas."""
        if not path.is_file():
            return None
        stat = path.stat()
        try:
            texts = _jsonl_texts(path.resolve(), stat.st_mtime_ns, stat.st_size)
        except AdapterStepError as exc:
            raise AdapterStepError(f"{self.name} : {exc}") from exc
        return texts.get(context.document_id)

    def _from_jsonl(self, text: str, context: RunContext) -> StepOutput:
        if context.workspace_uri is None:
            raise AdapterStepError(
                f"{self.name} : workspace requis ({self._label}.jsonl)."
            )
        data = text.encode("utf-8")
        output = workspace_artifact_path(
            context.workspace_uri, context.document_id, self._label, "txt"
        )
        output.write_bytes(data)  # octets écrits = octets hachés
        return StepOutput(
            artifacts={
                ArtifactType.RAW_TEXT: Artifact(
                    id=f"{context.document_id}:{self.name}:raw_text",
                    document_id=context.document_id,
                    type=ArtifactType.RAW_TEXT,
                    uri=str(output),
                    content_hash=compute_content_hash(data),
                )
            }
        )


__all__ = ["PrecomputedTextAdapter"]
