"""``DocContext`` — le sac d'entrées d'une métrique par-document : référence +
hypothèse déjà chargées/normalisées.

Extensibles **par ajout de champ**, chacun avec son consommateur — jamais spéculé.
"""

from __future__ import annotations

from dataclasses import dataclass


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
    #: La sortie notée n'a **pas de niveau texte** : son module le déclare
    #: (``segmentation_only``), l'exécution le pose (``StepLine.segmentation_only``).
    #: Un fait déclaré, jamais lu dans le contenu ; sans déclaration (appel direct),
    #: le niveau texte existe.
    segmentation_only: bool = False


__all__ = ["DocContext"]
