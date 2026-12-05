"""``TruthLayoutSource`` — ``IMAGE → LAYOUT`` depuis la vérité terrain posée près
de l'image (couche 5, QC segmentation Q7, D-323).

La chaîne **VV** du contrôle qualité de la segmentation (``PLAN_QC_SEGMENTATION.md``
§ 2) reconnaît, ligne à ligne, les lignes **de la vérité terrain** : le plafond de
ce que le reconnaisseur lit quand la segmentation est idéale. Il lui faut donc
entrer la mise en page de la VT dans le pipeline — ce que cette brique fait, et
rien d'autre.

Convention du corpus de campagne (``cinoc corpus qc``) : ``<stem>.gt.xml`` près de
``<stem>.png``, ALTO ou PAGE, reconnu au contenu (``parse_layout_xml``). Le texte
de la VT est lu avec la mise en page ; l'étape qui suit (fan-out par ligne) le
**remplace** ligne par ligne et ne le garde jamais, même pour une ligne perdue.

La brique **déclare** conserver les identifiants des régions : un pipeline qui part
d'elle hérite de la VT, et l'évaluation le sait (``app.filiation``) — la structure
de VV n'est jamais notée comme une segmentation, seul son texte l'est.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

from cinoc.adapters._workspace import workspace_artifact_path
from cinoc.domain.artifacts import Artifact, ArtifactType, compute_content_hash
from cinoc.domain.documents import DocumentRef
from cinoc.domain.errors import AdapterStepError, CinocError
from cinoc.formats.layout_xml import parse_layout_xml
from cinoc.pipeline.params import Param
from cinoc.pipeline.protocols import ParamValue
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import RunContext, StepOutput

_VERSION = "1.0"

#: Suffixe de la vérité terrain dans un corpus de campagne (celui que lit
#: ``cinoc corpus qc``).
TRUTH_SUFFIX = ".gt.xml"


def truth_path(image_path: Path) -> Path:
    """``<stem>.gt.xml`` près de l'image."""
    return image_path.with_name(image_path.stem + TRUTH_SUFFIX)


class TruthLayoutSource:
    """Lit la mise en page de la vérité terrain d'une page (voir le module)."""

    preserves_region_ids: ClassVar[bool] = True
    PARAMS: ClassVar[tuple[Param, ...]] = ()

    @property
    def name(self) -> str:
        return "truth_layout"

    @property
    def version(self) -> str:
        return _VERSION

    @property
    def input_types(self) -> frozenset[ArtifactType]:
        return frozenset({ArtifactType.IMAGE})

    @property
    def output_types(self) -> frozenset[ArtifactType]:
        return frozenset({ArtifactType.LAYOUT})

    def unit_inputs(self, document: DocumentRef) -> tuple[Path, ...]:
        """La VT lue pour ``document`` (clé de reprise)."""
        if document.image_uri is None:
            return ()
        return (truth_path(Path(document.image_uri)),)

    def files_read(self, document: DocumentRef) -> tuple[Path, ...]:
        """La VT effectivement lue : elle fonde la filiation (§ 2.4 d)."""
        return tuple(p for p in self.unit_inputs(document) if p.is_file())

    def execute(
        self,
        inputs: dict[ArtifactType, Artifact],
        params: dict[str, ParamValue],  # noqa: ARG002 — contrat Module
        context: RunContext,
        control: RunControl,
    ) -> StepOutput:
        control.raise_if_cancelled()
        image = inputs.get(ArtifactType.IMAGE)
        if image is None or image.uri is None:
            raise AdapterStepError(
                f"{self.name} : artefact IMAGE manquant ou sans URI."
            )
        source = truth_path(Path(image.uri))
        try:
            layout = parse_layout_xml(source.read_bytes())
        except OSError as exc:
            raise AdapterStepError(
                f"{self.name} : {source.name!r} absent ou illisible — {exc}"
            ) from exc
        except (CinocError, ValueError) as exc:
            raise AdapterStepError(
                f"{self.name} : {source.name!r} illisible — {exc}"
            ) from exc
        payload = layout.model_dump_json().encode("utf-8")
        out = (
            workspace_artifact_path(
                context.workspace_uri, context.document_id, self.name, "layout.json"
            )
            if context.workspace_uri
            else source.with_name(f"{source.stem}.{self.name}.layout.json")
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(payload)
        return StepOutput(
            artifacts={
                ArtifactType.LAYOUT: Artifact(
                    id=f"{context.document_id}:{self.name}:layout",
                    document_id=context.document_id,
                    type=ArtifactType.LAYOUT,
                    uri=str(out),
                    content_hash=compute_content_hash(payload),
                )
            }
        )


__all__ = ["TRUTH_SUFFIX", "TruthLayoutSource", "truth_path"]
