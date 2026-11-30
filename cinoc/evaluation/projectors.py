"""Projecteurs (couche 3) — convertissent un artefact vers le type qu'une
métrique consomme, sous le contrôle déclaratif d'une ``ProjectionSpec``.

Socle : ``layout_to_text`` — projette un ``CanonicalLayout`` vers du texte brut
en **ordre de lecture**, par ``formats.layout_text`` (l'unique projection). C'est
ce qui permet de noter une sortie **structurée** (ALTO/PAGE/LAYOUT) avec les
métriques **texte** (CER/WER) contre une référence
texte — sans coupler la métrique au format.

Premier consommateur de ``ProjectionSpec`` (réserve §9 levée). Les projecteurs
sont **first-party** (non pluggables, cf. CLAUDE.md §3) : résolution par un
lookup builtin, pas un registre injecté.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from cinoc.domain.errors import ProjectionError
from cinoc.domain.layout import CanonicalLayout
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.result import Qualifier
from cinoc.formats.layout_text import layout_order_by_id, layout_text

#: Valeur de paramètre admissible (miroir de ``ProjectionSpec.params``).
ParamValue = str | int | float | bool
#: Un projecteur : ``(représentation source, params) → représentation cible``.
Projector = Callable[[object, Mapping[str, ParamValue]], object]


def layout_to_text(representation: object, params: Mapping[str, ParamValue]) -> object:
    """Projette un ``CanonicalLayout`` en texte brut : ``formats.layout_text``,
    l'unique projection (une ligne par ligne, séparées par ``\\n``)."""
    if not isinstance(representation, CanonicalLayout):
        raise ProjectionError(
            "layout_to_text : un CanonicalLayout est attendu, reçu "
            f"{type(representation).__name__}."
        )
    return layout_text(representation)


def identity_text(representation: object, params: Mapping[str, ParamValue]) -> object:
    """Projection identité pour les représentations **texte** (str → str).

    Sert l'opt-in d'une référence ``REFERENCE_TEXT`` vers l'espace de comparaison
    ``RAW_TEXT`` : le texte est déjà chargé en ``str`` (couche 2), on le rend tel
    quel. Le *type* change (l'étiquette « référence OCR »), pas la représentation —
    c'est ce qui permet de noter un candidat contre une référence OCR via une vue
    dédiée, sans confondre cette référence avec une vérité-terrain manuelle.
    """
    if not isinstance(representation, str):
        raise ProjectionError(
            "identity_text : une représentation texte (str) est attendue, reçu "
            f"{type(representation).__name__}."
        )
    return representation


def layout_qualifiers(representation: object) -> tuple[Qualifier, ...]:
    """Les étiquettes qu'une projection de mise en page impose à l'observation :
    ``order_by_id`` quand un membre sans géométrie a été rangé par identifiant."""
    if isinstance(representation, CanonicalLayout) and layout_order_by_id(
        representation
    ):
        return ("order_by_id",)
    return ()


#: Les étiquettes que la projection **nommée** pose sur ce qu'elle projette ;
#: une projection absente de la table n'en pose aucune.
_QUALIFIERS: dict[str, Callable[[object], tuple[Qualifier, ...]]] = {
    "layout_to_text": layout_qualifiers,
}


def projection_qualifiers(name: str, representation: object) -> tuple[Qualifier, ...]:
    """Les étiquettes (``MetricScore.qualifiers``) de la projection ``name`` de
    ``representation``."""
    qualify = _QUALIFIERS.get(name)
    return () if qualify is None else qualify(representation)


_BUILTIN: dict[str, Projector] = {
    "layout_to_text": layout_to_text,
    "identity_text": identity_text,
}


def get_projector(name: str) -> Projector:
    """Résout un projecteur first-party par nom, ou lève ``EvaluationError``."""
    try:
        return _BUILTIN[name]
    except KeyError:
        raise EvaluationError(
            f"projecteur inconnu : {name!r} (disponibles : "
            f"{', '.join(sorted(_BUILTIN))})."
        ) from None


__all__ = [
    "Projector",
    "get_projector",
    "identity_text",
    "layout_to_text",
    "projection_qualifiers",
]
