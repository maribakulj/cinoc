"""``TesseractLayoutSegmenter`` — la mise en page **que Tesseract trouve lui-même**.

Le banc avait trois segmenteurs et tous supposaient un modèle en plus :
PP-DocLayout veut PaddleX, DocLayout-YOLO veut ses poids, le segmenteur distant
veut une adresse. Aucun ne faisait la chose la plus simple, et la plus utilisée :
**demander à Tesseract sa propre analyse de page**.

C'est pourtant la chaîne que la Library of Congress fait tourner en production
sur Chronicling America. Toutes les versions de NDNP-Open-OCR utilisent
« Tesseract's generalized layout detection model » ; le détecteur neuronal n'y
est qu'une **option** (v1.1+, modèle American Stories). Sans cette brique, le
banc ne pouvait pas exécuter la chaîne NDNP de référence — seulement sa variante
avancée, ce qui revenait à comparer un choix à lui-même.

Elle sert aussi de **second avis** au rattrapage (``gap_fill``) : NDNP croise la
lecture par régions avec une passe page entière, et c'est cette passe-là. Le
faire avec une mise en page pré-calculée aurait mimé la forme sans la substance.

Implémentation : une passe du binaire en sortie ALTO sur la page, relue par le
parseur ALTO du dépôt puis projetée en ``CanonicalLayout``. Aucun code de
détection ici — la détection **est** celle de Tesseract, et c'est le but.
Contrairement aux autres segmenteurs, les régions sortent **déjà remplies** :
Tesseract lit en même temps qu'il découpe, et jeter son texte pour le
redemander bloc par bloc paierait deux fois la même lecture.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import ClassVar

from cinoc.adapters._params import instance_label_param, instance_name, timeout_param
from cinoc.adapters.layout._base import layout_step_output
from cinoc.adapters.ocr._tesseract_cli import run_tesseract, tesseract_weight_paths
from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.errors import AdapterStepError, FormatError
from cinoc.domain.layout import CanonicalLayout, LayoutTextLevel
from cinoc.formats.alto.layout_map import alto_to_layout
from cinoc.formats.alto.parser import parse_alto
from cinoc.pipeline.params import Param
from cinoc.pipeline.protocols import ParamValue
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import RunContext, StepOutput

_VERSION = "1.0"

#: Défaut de NDNP-Open-OCR comme de Tesseract : analyse de page complète. C'est
#: le mode qui *fait* la segmentation ; un ``--psm 6`` traiterait la page comme
#: un bloc unique et il n'y aurait plus rien à découper.
DEFAULT_PSM = 3

DEFAULT_TIMEOUT = 300.0

#: Plafond de réglage (cf. ``adapters.ocr.tesseract``).
_TIMEOUT_MAX = 3600.0


class TesseractLayoutSegmenter:
    """``IMAGE → LAYOUT`` par l'analyse de page native de Tesseract."""

    #: Les régions sortent **déjà remplies** : Tesseract lit en même temps qu'il
    #: découpe (``Module.layout_text_level``).
    layout_text_level: ClassVar[LayoutTextLevel] = "present"

    #: Réglages acceptés (``pipeline.params``) : tout autre est refusé, nommé.
    PARAMS: ClassVar[tuple[Param, ...]] = (
        Param("lang", "str", "Langue(s) (fra+lat)", "Language(s) (fra+lat)",
              default="fra"),
        Param("psm", "int", "Découpe de page (psm)", "Page segmentation (psm)",
              default=DEFAULT_PSM, minimum=0, maximum=13),
        Param("oem", "int", "Moteur (oem)", "Engine mode (oem)",
              default=3, minimum=0, maximum=3),
        Param("dpi", "int", "Résolution imposée (défaut : celle du fichier)",
              "Forced resolution (default: the file's)", minimum=70, maximum=2400),
        timeout_param(DEFAULT_TIMEOUT),
        instance_label_param(),
    )

    #: **Vide, et ce n'est pas un oubli.** Tesseract découpe la page en blocs
    #: mais ne leur donne aucune classe sémantique : il ne dit pas « ceci est un
    #: article », il dit « ceci est un bloc de texte ». Un vocabulaire vide
    #: signifie donc « aucune classe à laquelle accrocher un réglage », et une
    #: table « classe → réglage » posée sur lui est une erreur de conception, pas
    #: une faute de frappe.
    LABELS: ClassVar[frozenset[str]] = frozenset()

    DOMAIN: ClassVar[str] = "générique (analyse de page, sans classe sémantique)"

    def __init__(
        self,
        *,
        lang: str = "fra",
        psm: int = DEFAULT_PSM,
        oem: int = 3,
        dpi: int | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        label: str | None = None,
    ) -> None:
        if not 0 <= psm <= 13:
            raise AdapterStepError(
                f"TesseractLayoutSegmenter : psm ∈ [0, 13], reçu {psm}."
            )
        if not 0 <= oem <= 3:
            raise AdapterStepError(
                f"TesseractLayoutSegmenter : oem ∈ [0, 3], reçu {oem}."
            )
        if not 0 < timeout <= _TIMEOUT_MAX:
            raise AdapterStepError(
                f"TesseractLayoutSegmenter : timeout ∈ ]0, {_TIMEOUT_MAX:g}] "
                f"secondes, reçu {timeout}."
            )
        #: Même raison que pour l'OCR : aucune valeur ne convient à toutes les
        #: tailles de page, et le défaut en perdait une sans recours.
        self._timeout = timeout
        if dpi is not None and not 70 <= dpi <= 2400:
            raise AdapterStepError(
                f"TesseractLayoutSegmenter : dpi ∈ [70, 2400], reçu {dpi}."
            )
        self._lang = lang
        self._psm = psm
        self._oem = oem
        #: Résolution imposée. Sans elle, tesseract croit les métadonnées du
        #: fichier : une numérisation déclarée à 96 DPI lui fait conclure une page
        #: d'un mètre de large, et son analyse de page rend « Empty page!! ».
        self._dpi = dpi
        self._label = label

    @property
    def name(self) -> str:
        return instance_name("tesseract_layout", self._label)

    @property
    def version(self) -> str:
        return _VERSION

    def system_binaries(self) -> tuple[str, ...]:
        """Le binaire lancé (voir ``TesseractAdapter.system_binaries``)."""
        return ("tesseract",)

    def weight_paths(self, settings: Mapping[str, object]) -> tuple[Path, ...]:
        """Les données de langue lues (D19) — celles de l'OCR Tesseract : la
        segmentation dépend du ``*.traineddata`` autant que la lecture."""
        return tesseract_weight_paths(self._lang, {self._psm})

    @property
    def input_types(self) -> frozenset[ArtifactType]:
        return frozenset({ArtifactType.IMAGE})

    @property
    def output_types(self) -> frozenset[ArtifactType]:
        return frozenset({ArtifactType.LAYOUT})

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
        if context.workspace_uri is None:
            raise AdapterStepError(
                f"{self.name} : workspace requis (RunContext.workspace_uri)."
            )
        timeout = max(0.001, context.deadline.clamp_to_remaining(self._timeout))
        alto = run_tesseract(
            image_path=image.uri,
            lang=self._lang,
            psm=self._psm,
            oem=self._oem,
            dpi=self._dpi,
            renderers=("alto",),
            workspace=context.workspace_uri,
            timeout=timeout,
            control=control,
            what="tesseract ALTO",
        ).get("alto")
        if alto is None:
            raise AdapterStepError(
                f"{self.name} : aucune sortie ALTO pour {image.uri!r}."
            )
        return layout_step_output(self._to_layout(alto), context, self.name)

    def _to_layout(self, alto: bytes) -> CanonicalLayout:
        """ALTO natif → ``CanonicalLayout``, par le parseur du dépôt.

        Un ALTO illisible est une **erreur d'étape**, pas une page vide : rendre
        une page sans région ferait passer une panne de Tesseract pour un
        document blanc, et le CER l'attribuerait au moteur.
        """
        try:
            return alto_to_layout(parse_alto(alto))
        except (ValueError, FormatError) as exc:
            raise AdapterStepError(
                f"{self.name} : ALTO de Tesseract illisible — {exc}"
            ) from exc


__all__ = ["DEFAULT_PSM", "TesseractLayoutSegmenter"]
