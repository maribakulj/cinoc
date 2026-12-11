"""``GraniteDoclingReader`` — Granite Docling V2 : la page **lue et découpée** en
une passe (``IMAGE → LAYOUT``).

Granite Docling (IBM) convertit une image de document en DocLang : des éléments
typés, localisés, avec leur texte (``formats.doclang``). Comme ``tesseract_layout``,
la brique rend donc une mise en page **déjà remplie**, et sert aux deux rôles :

- **segmenteur** (page entière) : ses éléments sont les blocs, leur texte celui que
  le modèle lit d'une traite ;
- **lecteur de bloc** (fan-out) : chaque bloc découpé lui est soumis comme une
  petite image ; le fan-out regreffe ses lignes dans le bloc. DocLang ne localise
  pas les lignes : elles arrivent **sans géométrie** et leur texte se range par la
  boîte du bloc (D-335).

Le modèle n'est pas embarqué : la brique **délègue** à un serveur compatible OpenAI
(``vllm serve`` des poids de Granite, le chemin que recommande la fiche du modèle),
à l'adresse ``endpoint`` — le GPU est là où tourne le serveur, Cinoc orchestre. La
requête est celle de la fiche : l'image en ``data:`` puis le texte ``<doclang>``,
température nulle, jetons spéciaux gardés (``skip_special_tokens`` faux : sans eux
les balises DocLang disparaissent). ``httpx`` (dépendance de base) est importé
paresseusement ; l'appel passe par ``call_resilient`` sous le créneau du serveur.

Une réponse sans texte ou illisible est une **erreur d'étape**, jamais une page
vide : une panne du serveur ne doit pas passer pour un document blanc. Une réponse
arrêtée par ``max_tokens`` est gardée et **déclarée coupée**
(``StepOutput.truncation``, D-340) : une page de presse dense dépasse le défaut, et
ses blocs manquants passeraient sinon pour des blocs que le modèle n'a pas vus.

Une page plus grande que l'entrée du modèle (:data:`NATIVE_PIXELS`) y arrive réduite.
``band_pixels`` la fait lire **par bandes** d'au plus autant de pixels, recousues
(:mod:`~cinoc.adapters.layout._bands`, D-342) ; nul, la page part d'un seul tenant.
"""

from __future__ import annotations

import base64
from dataclasses import replace
from pathlib import Path
from typing import Any, ClassVar

from cinoc.adapters._native import validate_endpoint
from cinoc.adapters._params import instance_label_param, instance_name, timeout_param
from cinoc.adapters._resilience import call_resilient, request_timeout, step_deadline
from cinoc.adapters.images import image_size
from cinoc.adapters.layout._bands import band_edges, stitch
from cinoc.adapters.layout._base import layout_step_output
from cinoc.adapters.layout.crop import crop_region
from cinoc.adapters.llm._base import page_media_type
from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.errors import AdapterStepError
from cinoc.domain.layout import CanonicalLayout, LayoutTextLevel
from cinoc.formats.doclang import doclang_to_layout
from cinoc.pipeline.params import Param
from cinoc.pipeline.protocols import ParamValue
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import RunContext, StepOutput

_VERSION = "1.0"

#: L'invite de la fiche du modèle : la conversion en DocLang.
PROMPT = "<doclang>"

DEFAULT_MAX_TOKENS = 8192
DEFAULT_TIMEOUT = 600.0

#: Ce que Granite Docling V2 voit sans réduction : 32 tuiles de 512 × 512 pixels.
NATIVE_PIXELS = 32 * 512 * 512


class GraniteDoclingReader:
    """``IMAGE → LAYOUT`` par Granite Docling servi à ``endpoint`` (voir le
    module)."""

    #: Les régions sortent remplies : le modèle lit en même temps qu'il découpe.
    layout_text_level: ClassVar[LayoutTextLevel] = "present"

    PARAMS: ClassVar[tuple[Param, ...]] = (
        Param("endpoint", "str", "Serveur compatible OpenAI (…/v1)",
              "OpenAI-compatible server (…/v1)", required=True),
        Param("model", "str", "Modèle servi", "Served model",
              default="granite-docling-v2-2b"),
        Param("max_tokens", "int", "Jetons au plus", "Max tokens",
              default=DEFAULT_MAX_TOKENS, minimum=16, maximum=32768),
        Param("band_pixels", "int", "Pixels par bande (0 : page entière)",
              "Pixels per band (0: whole page)", default=0, minimum=0),
        timeout_param(DEFAULT_TIMEOUT),
        instance_label_param(),
    )  # fmt: skip

    #: Les balises DocLang, telles que le modèle les rend (``region_type``).
    LABELS: ClassVar[frozenset[str]] = frozenset(
        {"text", "heading", "title", "page_header", "page_footer", "picture",
         "caption", "footnote", "list_item", "table", "formula", "code", "label"}
    )  # fmt: skip

    DOMAIN: ClassVar[str] = "documents imprimés, conversion DocLang (IBM)"

    def __init__(
        self,
        *,
        endpoint: str,
        model: str = "granite-docling-v2-2b",
        max_tokens: int = DEFAULT_MAX_TOKENS,
        band_pixels: int = 0,
        timeout: float = DEFAULT_TIMEOUT,
        label: str | None = None,
    ) -> None:
        self._base_url = validate_endpoint(endpoint, "GraniteDoclingReader", "endpoint")
        if not model.strip():
            raise AdapterStepError("GraniteDoclingReader : modèle vide.")
        if not 16 <= max_tokens <= 32768:
            raise AdapterStepError(
                f"GraniteDoclingReader : max_tokens ∈ [16, 32768], reçu {max_tokens}."
            )
        if band_pixels != 0 and band_pixels < 512 * 512:
            raise AdapterStepError(
                "GraniteDoclingReader : band_pixels nul (page entière) ou au moins "
                f"une tuile du modèle (262144), reçu {band_pixels}."
            )
        if not 0 < timeout <= 3600:
            raise AdapterStepError(
                f"GraniteDoclingReader : timeout ∈ ]0, 3600] secondes, reçu {timeout}."
            )
        self._model = model
        self._max_tokens = max_tokens
        self._band_pixels = band_pixels
        self._timeout = timeout
        self._label = label

    @property
    def name(self) -> str:
        return instance_name("granite_docling", self._label)

    @property
    def version(self) -> str:
        return _VERSION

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
        path = Path(image.uri)
        size = image_size(path)
        if size is None:
            raise AdapterStepError(f"{self.name} : image illisible ({path.name}).")
        width, height = size
        edges = band_edges(width, height, self._band_pixels)
        count = len(edges) - 1
        pages, cut = [], []
        for k, (top, bottom) in enumerate(zip(edges, edges[1:], strict=False), 1):
            control.raise_if_cancelled()
            part = path
            if count > 1:
                box = (0.0, top / height, 1.0, bottom / height)
                band = crop_region(image, box, f"{self.name}:bande{k}", context)
                part = Path(band.uri or "")
            body = self._convert(self._data_url(part), context, control)
            text = completion_text(body, self.name)
            pages.append(self.to_layout(text, (width, bottom - top)).pages[0])
            if stopped_by_length(body):
                cut.append(k)
        output = layout_step_output(stitch(pages, edges, width), context, self.name)
        if not cut:
            return output
        where = f", bandes {', '.join(map(str, cut))} sur {count}" if count > 1 else ""
        return replace(
            output,
            truncation=f"{self.name} : réponse coupée par un plafond de jetons "
            f"(raison d'arrêt 'length', max_tokens={self._max_tokens}{where})",
        )

    def _data_url(self, path: Path) -> str:
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise AdapterStepError(f"{self.name} : image illisible : {exc}") from exc
        media = page_media_type(path, self.name)
        return f"data:{media};base64,{base64.b64encode(data).decode('ascii')}"

    def to_layout(self, doclang: str, size: tuple[int, int]) -> CanonicalLayout:
        """DocLang → ``CanonicalLayout`` à la taille de l'image lue."""
        try:
            return doclang_to_layout(doclang, width=size[0], height=size[1])
        except ValueError as exc:
            raise AdapterStepError(f"{self.name} : DocLang illisible — {exc}") from exc

    def _convert(self, url: str, context: RunContext, control: RunControl) -> object:
        import httpx

        deadline = step_deadline(context.deadline, self._timeout)
        payload = {
            "model": self._model,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": url}},
                {"type": "text", "text": PROMPT},
            ]}],
            "temperature": 0.0,
            "max_tokens": self._max_tokens,
            "skip_special_tokens": False,
        }  # fmt: skip

        def _post() -> Any:
            with httpx.Client(timeout=request_timeout(deadline)) as client:
                response = client.post(
                    f"{self._base_url}/chat/completions", json=payload
                )
                response.raise_for_status()
                return response.json()

        try:
            body = call_resilient(
                "granite_docling", _post, deadline=deadline,
                endpoint=self._base_url, control=control,
            )  # fmt: skip
        except (httpx.HTTPError, ValueError) as exc:
            raise AdapterStepError(
                f"{self.name} : appel au serveur échoué : {exc}"
            ) from exc
        return body


def completion_text(body: object, owner: str) -> str:
    """Le texte d'une réponse ``chat/completions`` ; vide ou absent → erreur."""
    try:
        text = body["choices"][0]["message"]["content"]  # type: ignore[index]
    except (KeyError, IndexError, TypeError) as exc:
        raise AdapterStepError(f"{owner} : réponse inattendue du serveur.") from exc
    if not isinstance(text, str) or not text.strip():
        raise AdapterStepError(f"{owner} : le serveur n'a rendu aucun texte.")
    return text


def stopped_by_length(body: object) -> bool:
    """La réponse s'est-elle arrêtée au plafond de jetons (``finish_reason``) ?"""
    try:
        reason = body["choices"][0]["finish_reason"]  # type: ignore[index]
    except (KeyError, IndexError, TypeError):
        return False
    return bool(reason == "length")


__all__ = ["NATIVE_PIXELS", "PROMPT", "GraniteDoclingReader", "completion_text"]
