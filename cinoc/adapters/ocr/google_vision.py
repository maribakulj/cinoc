"""``GoogleVisionAdapter`` — OCR cloud (Google Cloud Vision REST), facturé à l'image.

Moteur cloud **first-party**. On vise l'**API REST** (``httpx``) plutôt que le SDK
``google-cloud-vision`` (gRPC + auth ADC service-account, lourd et difficile à
rejouer) : transport léger, **testable par cassette HTTP**, auth par **clé d'API**
(``GOOGLE_VISION_API_KEY``). Implémente le ``Module`` Protocol **directement** ;
``httpx`` (dépendance de base) est importé **paresseusement** dans
``_invoke_google_vision`` (mockable, CI sans clé ni réseau).

Sortie : ``fullTextAnnotation.text`` de ``DOCUMENT_TEXT_DETECTION`` — le texte
dense d'une page (le bon mode pour des documents, ≠ ``TEXT_DETECTION`` épars) —
lu par :func:`_extract_text` dans le corps de la réponse, gardé entier en sidecar
``NATIVE_JSON`` (pages, blocs, confiances, langue). La clé, passée en *query
string*, n'est pas dans le corps.

Confiances (``CONFIDENCES``) : ``fullTextAnnotation.pages[].blocks[].paragraphs[]
.words[]`` porte, par mot, ``confidence`` ∈ [0, 1] et ses ``symbols`` (le texte
du mot est leur concaténation) — lues par :func:`_confidences` sur le même corps.

Délai fini (``timeout``, défaut 120 s, retries compris) ; l'appel passe par
``call_resilient`` (429, 5xx, transport). Facturé à l'image : chaque tentative
facturable est comptée (règle : ``adapters/_resilience``).
"""

from __future__ import annotations

import os
from base64 import b64encode
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from cinoc.adapters._params import label_param, timeout_param
from cinoc.adapters._resilience import (
    DEFAULT_OCR_TIMEOUT,
    BillingMeter,
    call_resilient,
    cut_on_cancel_hooks,
    request_timeout,
    step_deadline,
    validate_timeout,
)
from cinoc.adapters.ocr._base import run_remote_image_to_text, word_confidence
from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.confidence import ConfidenceToken
from cinoc.domain.deadline import Deadline
from cinoc.domain.errors import AdapterStepError
from cinoc.pipeline.params import Param
from cinoc.pipeline.protocols import ParamValue
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import RunContext, StepOutput

if TYPE_CHECKING:  # annotations seules — pas d'import httpx au chargement du module
    import httpx

#: 1.1 : la réponse native est publiée en sidecar (``NATIVE_JSON``) ; le texte
#: ne change pas. 1.2 : les confiances par mot sont publiées (``CONFIDENCES``).
_VERSION = "1.2"
_ENDPOINT = "https://vision.googleapis.com/v1/images:annotate"
_API_KEY_ENV = "GOOGLE_VISION_API_KEY"
_FEATURE = "DOCUMENT_TEXT_DETECTION"


def _extract_text(payload: object) -> str:
    """Texte de la 1ʳᵉ réponse Vision ; erreur par image → ``AdapterStepError``.

    Forme : ``{"responses": [{"fullTextAnnotation": {"text": …}}]}`` (ou
    ``{"error": {"message": …}}`` pour un échec par image). Aucun texte détecté
    (page blanche) → ``""`` — un résultat valide, pas une erreur. **Pur** : la
    seule lecture du texte, à l'exécution comme à la relecture d'un sidecar.
    """
    if not isinstance(payload, dict):
        raise AdapterStepError("google_vision : réponse JSON inattendue (objet).")
    responses = payload.get("responses")
    if not isinstance(responses, list) or not responses:
        raise AdapterStepError("google_vision : réponse sans 'responses'.")
    first = responses[0]
    if not isinstance(first, dict):
        raise AdapterStepError("google_vision : 'responses[0]' inattendu.")
    error = first.get("error")
    if isinstance(error, dict) and error:
        message = error.get("message", "erreur sans message")
        raise AdapterStepError(f"google_vision : erreur API : {message}")
    annotation = first.get("fullTextAnnotation")
    if isinstance(annotation, dict):
        text = annotation.get("text")
        return str(text).strip() if text else ""
    return ""


def _confidences(payload: object) -> list[ConfidenceToken]:
    """Confiances par mot de la 1ʳᵉ réponse — **pur**.

    Le texte d'un mot est la concaténation de ses ``symbols`` ; un mot sans
    ``confidence`` (ou hors [0, 1]) n'en reçoit pas — ni 0, ni celle de son
    paragraphe : il est omis.
    """
    responses = payload.get("responses") if isinstance(payload, dict) else None
    first = responses[0] if isinstance(responses, list) and responses else None
    annotation = first.get("fullTextAnnotation") if isinstance(first, dict) else None
    tokens: list[ConfidenceToken] = []
    for word in _words(annotation):
        symbols = word.get("symbols")
        text = "".join(
            str(symbol.get("text", ""))
            for symbol in (symbols if isinstance(symbols, list) else ())
            if isinstance(symbol, dict)
        )
        token = word_confidence(text, word.get("confidence"))
        if token is not None:
            tokens.append(token)
    return tokens


def _words(annotation: object) -> list[dict[str, Any]]:
    """Les mots d'une ``TextAnnotation``, dans l'ordre pages → blocs →
    paragraphes → mots."""
    nodes: list[object] = [annotation]
    for level in ("pages", "blocks", "paragraphs", "words"):
        nodes = [
            child
            for node in nodes
            if isinstance(node, dict) and isinstance(node.get(level), list)
            for child in node[level]
        ]
    return [node for node in nodes if isinstance(node, dict)]


def _invoke_google_vision(
    *,
    image_path: str,
    deadline: Deadline,
    api_key: str,
    control: RunControl | None = None,
    meter: BillingMeter | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """POST l'image à Vision et rend le corps JSON. ``transport`` injecté → cassette.

    Endpoint **fixe et de confiance** (Google) : pas de durcissement anti-SSRF (≠
    importeurs de corpus, dont l'URL vient de l'utilisateur). La clé d'API est en
    *query string* (jamais journalisée : les messages d'erreur ne portent que le
    statut). ``httpx`` paresseux : importer ce module n'exige pas l'extra.
    """
    import httpx
    content = b64encode(Path(image_path).read_bytes()).decode("ascii")
    body = {
        "requests": [
            {"image": {"content": content}, "features": [{"type": _FEATURE}]}
        ]
    }
    ctrl = control if control is not None else RunControl()
    try:
        # Un arrêt coupe l'appel en vol (``cut_on_cancel_hooks``) : ``close()``
        # d'un autre fil ne réveille pas une lecture bloquante.
        with httpx.Client(
            timeout=request_timeout(deadline),
            transport=transport,
            event_hooks=cut_on_cancel_hooks(ctrl),
        ) as client:

            def annotate() -> object:
                response = client.post(
                    _ENDPOINT,
                    params={"key": api_key},
                    json=body,
                    timeout=request_timeout(deadline),
                )
                response.raise_for_status()
                return response.json()

            data = call_resilient(
                "google_vision",
                annotate,
                deadline=deadline,
                control=ctrl,
                meter=meter,
                billable=True,
                sleep=sleep,
            )
    except httpx.HTTPStatusError as exc:
        raise AdapterStepError(
            f"google_vision : statut HTTP {exc.response.status_code}."
        ) from exc
    except httpx.HTTPError as exc:
        raise AdapterStepError(
            f"google_vision : échec de transport : {type(exc).__name__}."
        ) from exc
    if not isinstance(data, dict):
        raise AdapterStepError("google_vision : réponse JSON inattendue (objet).")
    return data


class GoogleVisionAdapter:
    """OCR cloud Google Vision : ``IMAGE`` → ``RAW_TEXT`` + ``NATIVE_JSON`` +
    ``CONFIDENCES``."""

    #: Réglages acceptés (``pipeline.params``) : tout autre est refusé, nommé.
    PARAMS: ClassVar[tuple[Param, ...]] = (
        label_param(),
        timeout_param(DEFAULT_OCR_TIMEOUT),
    )

    def __init__(self, *, label: str, timeout: object = DEFAULT_OCR_TIMEOUT) -> None:
        if not label or not all(c.isalnum() or c in "_-" for c in label):
            raise AdapterStepError(f"google_vision : label invalide {label!r}.")
        self._label = label
        self._timeout = validate_timeout(timeout, "google_vision")

    @property
    def name(self) -> str:
        return f"google_vision:{self._label}"

    @property
    def version(self) -> str:
        return _VERSION

    @property
    def input_types(self) -> frozenset[ArtifactType]:
        return frozenset({ArtifactType.IMAGE})

    @property
    def output_types(self) -> frozenset[ArtifactType]:
        return frozenset(
            {ArtifactType.RAW_TEXT, ArtifactType.NATIVE_JSON, ArtifactType.CONFIDENCES}
        )

    def execute(
        self,
        inputs: dict[ArtifactType, Artifact],
        params: dict[str, ParamValue],
        context: RunContext,
        control: RunControl,
    ) -> StepOutput:
        deadline = step_deadline(context.deadline, self._timeout)

        def call(image_uri: str, meter: BillingMeter) -> dict[str, Any]:
            api_key = os.environ.get(_API_KEY_ENV)
            if not api_key:
                raise AdapterStepError(f"{self.name} : {_API_KEY_ENV} manquante.")
            return _invoke_google_vision(
                image_path=image_uri,
                deadline=deadline,
                api_key=api_key,
                control=control,
                meter=meter,
            )

        return run_remote_image_to_text(
            name=self.name,
            label=self._label,
            inputs=inputs,
            context=context,
            control=control,
            call=call,
            extract=_extract_text,
            confidences=_confidences,
        )


__all__ = ["GoogleVisionAdapter"]
