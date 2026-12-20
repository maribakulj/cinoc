"""Chargement d'un artefact vers sa représentation comparable.

Le runner compare des **représentations** (``str`` pour le texte), pas des
artefacts bruts. Charge aujourd'hui le texte (``RAW_TEXT``/``CORRECTED_TEXT``) via
la couche 2 ; les autres types (``LAYOUT``…) arrivent avec leur tranche.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.errors import FormatError
from cinoc.domain.evaluation import EvaluationView
from cinoc.domain.layout import CanonicalLayout, Line, Region
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.ner import EntitySet, parse_entities
from cinoc.formats.layout_xml import layout_xml_kind, parse_layout_xml
from cinoc.formats.text import (
    NORMALIZATION_PROFILES,
    NormalizationProfile,
    get_builtin_profile,
    read_plaintext,
)

_TEXT_TYPES = frozenset(
    {
        ArtifactType.RAW_TEXT,
        ArtifactType.CORRECTED_TEXT,
        ArtifactType.REFERENCE_TEXT,
    }
)


def load_representation(uri: str, artifact_type: ArtifactType) -> object:
    """Charge le contenu pointé par ``uri`` dans sa représentation comparable."""
    try:
        data = Path(uri).read_bytes()
    except OSError as exc:
        raise EvaluationError(
            f"représentation illisible ({artifact_type.value}) : "
            f"{uri!r} ({exc})."
        ) from exc
    if artifact_type in _TEXT_TYPES:
        try:
            return read_plaintext(data)
        except UnicodeDecodeError as exc:
            # Un octet non UTF-8 rend la sortie (ou la vérité terrain)
            # illisible : un fait de l'unité, jamais la perte du run (D9).
            raise EvaluationError(
                f"texte non UTF-8 ({artifact_type.value}) : {uri!r} ({exc})."
            ) from exc
    if artifact_type is ArtifactType.LAYOUT:
        return _load_layout(uri, data)
    if artifact_type is ArtifactType.ENTITIES:
        return _load_entities(uri, data)
    raise EvaluationError(
        f"représentation non chargeable pour le type {artifact_type.value!r}."
    )


#: Marque d'ordre des octets UTF-8 : certains outils d'édition de vérité terrain
#: l'écrivent en tête du PAGE ; elle masquait le ``<`` du flair (D-314).
_UTF8_BOM = b"\xef\xbb\xbf"


def _load_layout(uri: str, data: bytes) -> CanonicalLayout:
    """Charge un ``CanonicalLayout`` depuis du JSON natif, de l'ALTO ou du PAGE.

    XML (premier octet non-blanc ``<``, après un éventuel BOM UTF-8) → ALTO ou
    PAGE selon le marqueur de racine (``PcGts``/``pagecontent`` = PAGE, sinon
    ALTO) ; autrement JSON sérialisé d'un ``CanonicalLayout``. Le BOM n'est
    qu'écarté du flair : le parseur XML le lit lui-même (D-314).
    """
    if data.removeprefix(_UTF8_BOM).lstrip()[:1] == b"<":
        try:
            return parse_layout_xml(data)
        except (ValueError, FormatError) as exc:
            raise EvaluationError(
                f"{layout_xml_kind(data)} illisible en layout ({uri!r}) : {exc}"
            ) from exc
    try:
        return CanonicalLayout.model_validate_json(data)
    except ValueError as exc:
        raise EvaluationError(f"CanonicalLayout invalide ({uri!r}) : {exc}") from exc


def _load_entities(uri: str, data: bytes) -> EntitySet:
    """Charge un ``EntitySet`` depuis un sidecar ``{"text", "entities"}``."""
    try:
        return parse_entities(data)
    except EvaluationError as exc:
        raise EvaluationError(f"entités illisibles ({uri!r}) : {exc}") from exc


def view_profile(view: EvaluationView) -> NormalizationProfile | None:
    """Le profil que la vue applique ; ``None`` = comparaison brute.

    Un nom inconnu lève ``EvaluationError`` : il n'y a pas de repli silencieux
    sur un autre profil. Le rapport le lit ici pour **dire** la convention
    (D-285) — la même résolution que celle qui a préparé les textes.
    """
    if view.normalization_profile is None:
        return None
    if view.custom_profile is not None:
        return _custom_profile(view.normalization_profile, view.custom_profile)
    try:
        return get_builtin_profile(view.normalization_profile)
    except KeyError as exc:
        raise EvaluationError(str(exc)) from exc


def _custom_profile(name: str, definition: Mapping[str, Any]) -> NormalizationProfile:
    """Le profil que **définit** une vue (``custom_profile``), sous son nom. Un nom
    déjà pris par un profil intégré est refusé : il désignerait deux conventions."""
    if name in NORMALIZATION_PROFILES:
        raise EvaluationError(
            f"profil {name!r} : ce nom est celui d'un profil intégré ; donnez un "
            "autre nom au profil défini par la vue, ou retirez sa définition."
        )
    try:
        return NormalizationProfile.from_declaration(name, definition)
    except (ValueError, FormatError) as exc:
        raise EvaluationError(f"profil {name!r} : définition invalide : {exc}") from exc


def text_folder(view: EvaluationView) -> Callable[[str], str] | None:
    """La normalisation de la vue (profil + ``char_exclude``), résolue une fois ;
    ``None`` quand elle ne change rien (comparaison brute, rien d'exclu)."""
    profile = view_profile(view)
    excluded = frozenset(view.char_exclude or ())
    if profile is None and not excluded:
        return None

    def fold(text: str) -> str:
        if profile is not None:
            text = profile.normalize(text)
        if excluded:
            text = "".join(char for char in text if char not in excluded)
        return text

    return fold


def prepare_text(text: str, view: EvaluationView) -> str:
    """Applique la normalisation de la vue (profil + ``char_exclude``) à un texte.

    **La** définition de « préparé comme au scoring » : le runner et les
    analyses qui chargent leurs propres textes (bilan de correction) passent
    par ici — une seule implémentation, symétrique GT/hypothèse.
    """
    fold = text_folder(view)
    return text if fold is None else fold(text)


def prepare(representation: object, view: EvaluationView) -> object:
    """Applique la normalisation de la vue au texte : celui d'un texte, ou celui de
    chaque ligne d'une mise en page (D-435) ; les entités gardent leurs formes."""
    if isinstance(representation, CanonicalLayout):
        return prepare_layout(representation, view)
    if isinstance(representation, str):
        return prepare_text(representation, view)
    return representation


def prepare_layout(layout: CanonicalLayout, view: EvaluationView) -> CanonicalLayout:
    """La même normalisation, appliquée au texte de chaque ligne (et de chaque mot)
    d'une mise en page : les CER de la vue ``structure`` comparent ce que le
    résultat dit qu'ils comparent (D-285, D-435). Géométrie, identifiants et ordre
    ne changent pas.

    **Ligne par ligne** : un profil qui recolle une césure (``dehyphenated``) ne
    recolle rien d'une ligne à l'autre ; la mise en page garde ses lignes. Un texte
    de ligne qui contient un saut de ligne (une sortie scindée plus tard, une VT
    JSON) est préparé morceau par morceau : le saut reste un saut, comme entre deux
    lignes, au lieu de devenir une espace."""
    whole = text_folder(view)
    if whole is None:
        return layout

    def fold(text: str) -> str:
        return "\n".join(whole(part) for part in text.split("\n"))

    def line(item: Line) -> Line:
        words = tuple(w.model_copy(update={"text": fold(w.text)}) for w in item.words)
        return item.model_copy(update={"text": fold(item.text), "words": words})

    def region(item: Region) -> Region:
        return item.model_copy(
            update={
                "lines": tuple(line(x) for x in item.lines),
                "regions": tuple(region(x) for x in item.regions),
            }
        )

    pages = tuple(
        page.model_copy(update={"regions": tuple(region(r) for r in page.regions)})
        for page in layout.pages
    )
    return layout.model_copy(update={"pages": pages})


__all__ = [
    "load_representation",
    "prepare",
    "prepare_layout",
    "prepare_text",
    "text_folder",
    "view_profile",
]
