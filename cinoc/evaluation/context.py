"""``DocContext`` / ``CrossEngineContext`` — sacs d'entrées des métriques.

- ``DocContext`` (par-document) : référence + hypothèse déjà chargées/normalisées.
- ``CrossEngineContext`` (inter-moteurs) : pour une métrique de base, la suite des
  valeurs par-document de chaque pipeline, **alignée par document**.

Extensibles **par ajout de champ**, chacun avec son consommateur — jamais spéculé.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction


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


@dataclass(frozen=True)
class CrossEngineContext:
    """Entrées d'une métrique inter-moteurs, pour une métrique de base.

    ``per_pipeline`` : pour chaque pipeline, ses scalaires **exacts** par document
    (sur D^M) de la métrique de base, **alignés par document** (``None`` = hors de
    D^M, ou sans statistique) — des ``Fraction`` : deux valeurs exactement égales
    gardent le même rang. ``seed`` et ``draws`` : la graine et le nombre de tirages
    des permutations de rangs au-delà de 2^16.
    """

    metric: str
    per_pipeline: Mapping[str, tuple[Fraction | None, ...]]
    seed: int = 0
    draws: int = 9_999


__all__ = ["CrossEngineContext", "DocContext"]
