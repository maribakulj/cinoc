"""``DocContext`` — le sac d'entrées d'une métrique par-document : référence +
hypothèse déjà chargées/normalisées.

Extensibles **par ajout de champ**, chacun avec son consommateur — jamais spéculé.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from cinoc.domain.documents import FidelityProbe
from cinoc.domain.evaluation import CharacterUnit
from cinoc.domain.layout import CanonicalLayout, ResolvedTextLevel


@dataclass(frozen=True)
class DocContext:
    """Entrées d'une métrique pour un document donné."""

    document_id: str
    reference: object
    hypothesis: object
    #: La sortie est **déclarée incomplète** par l'étape (ou perdue : échec noté
    #: comme une sortie vide) : un niveau texte absent de l'hypothèse y est une
    #: part **manquante**, notée en suppressions, et non un « niveau absent »
    #: qui rendrait la métrique non applicable (``CLAUDE.md`` §3).
    partial: bool = False
    #: Filiation **vérifiée** de la mise en page noté (§ 2.4 a, étape 1) : sa
    #: chaîne a consommé les octets de la vérité terrain et chacune de ses étapes
    #: déclare conserver les identifiants de région. Ce n'est lisible dans aucune
    #: des deux mises en page — la même paire (référence, hypothèse) s'apparie
    #: autrement selon qu'elle descend de la vérité terrain ou non —, l'exécution
    #: le déclare (``StepLine.layout_inherited``) et le runner le pose ici.
    inherited: bool = False
    #: Le niveau texte **déclaré** de la sortie notée (``StepLine.layout_text_level``) :
    #: ``absent``, elle n'a pas de texte (un segmenteur). Un fait déclaré, jamais lu
    #: dans le contenu ; sans déclaration (appel direct), le niveau texte existe.
    layout_text_level: ResolvedTextLevel = "present"
    #: Les deux textes **avant** le profil de la vue (zones exclues retirées) :
    #: ce que l'index des erreurs aligne pour montrer, à part, les différences
    #: que le profil replie (G4, D-407). Aucune métrique ne les lit.
    raw_reference: str | None = None
    raw_hypothesis: str | None = None
    #: Les deux **mises en page** avant le profil (référence, hypothèse), pour la
    #: même raison (D-435) ; ``None`` pour un texte. Aucune métrique ne les lit.
    raw_layouts: tuple[CanonicalLayout, CanonicalLayout] | None = None
    #: Les sondes de fidélité du document, **préparées comme la référence** (la
    #: forme passe par le profil de la vue : on la cherche dans le texte normalisé).
    #: Seule ``rewrite_rate`` les lit ; vide hors d'un texte.
    probes: tuple[FidelityProbe, ...] = ()
    #: L'unité du caractère de la vue (D-453) : ``cer``, ``cer_diplo`` et
    #: ``char_accuracy`` la lisent.
    character_unit: CharacterUnit = "codepoint"


@dataclass(frozen=True)
class ScoredTexts:
    """Les textes d'une unité notée en texte : ceux que comparent les métriques
    texte de la vue (normalisés), et les mêmes **avant** son profil."""

    view: str
    pipeline: str
    document: str
    reference: str
    hypothesis: str
    raw_reference: str | None
    raw_hypothesis: str | None


@dataclass(frozen=True)
class ScoredLayouts:
    """Les mises en page d'une unité notée en mise en page : le contexte même de
    ses métriques."""

    view: str
    pipeline: str
    document: str
    context: DocContext


#: Reçoit ce que comparent les métriques de chaque unité notée en texte (D-406) ou
#: en mise en page (D-416).
ScoredSink = Callable[[ScoredTexts | ScoredLayouts], None]


def send_scored(
    sink: ScoredSink,
    unit: tuple[str, str, str],
    text: DocContext | None,
    layout: DocContext | None,
) -> None:
    """Donne à ``sink`` les contextes de l'unité (vue, pipeline, document)."""
    if text is not None:
        sink(
            ScoredTexts(
                *unit,
                str(text.reference),
                str(text.hypothesis),
                text.raw_reference,
                text.raw_hypothesis,
            )
        )
    if layout is not None:
        sink(ScoredLayouts(*unit, layout))


__all__ = [
    "DocContext",
    "ScoredLayouts",
    "ScoredSink",
    "ScoredTexts",
    "send_scored",
]
