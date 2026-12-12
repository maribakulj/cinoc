"""Les événements de structure d'une page, définis **une fois** (E5, D-414) —
couche 3.

Tous se lisent sur l'appariement des lignes
(:class:`~cinoc.evaluation.line_matching.LinePageMatch` : la bijection et toutes
les paires candidates). Les métriques de lignes (``metrics/lines``) et le coût
par région de la VT (``region_attribution``) les comptaient chacun de leur côté,
avec deux copies de la même règle ; ils les lisent ici.

- **manquée** : une ligne de la VT qu'aucune ligne de la sortie ne touche — la zone
  que la segmentation perd ;
- **coupée** : une ligne de la VT dont plusieurs lignes de la sortie sont
  candidates (scission) ;
- **fusionnée** : une ligne de la VT candidate d'une ligne de la sortie qui en a
  plusieurs (deux lignes, ou deux colonnes, lues en une) ;
- **traversante** : une ligne de la sortie candidate de lignes de **plusieurs
  régions** de la VT (une colonne ou un bloc traversé) ; côté VT, une ligne dont
  une candidate traverse ;
- **parasite** : une ligne de la sortie qu'aucune ligne de la VT ne touche ;
- **déplacées** : le moins de lignes appariées à déplacer pour que la sortie
  suive l'ordre de chaque région de la VT (un bloc lu ailleurs que sa place).
"""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass

from cinoc.evaluation.line_matching import LinePageMatch


@dataclass(frozen=True)
class LineEvents:
    """Les événements d'une page : des indices de lignes (VT ou sortie)."""

    missed: frozenset[int]
    split: frozenset[int]
    merged: frozenset[int]
    #: Lignes de la sortie qui traversent des régions de la VT.
    crossing: frozenset[int]
    #: Lignes de la VT dont une candidate traverse.
    crossed: frozenset[int]
    spurious: frozenset[int]
    #: Lignes de la sortie candidates d'au moins une ligne de la VT.
    touching: frozenset[int]
    misplaced: int


def line_events(page: LinePageMatch) -> LineEvents:
    """Les événements de structure de ``page``."""
    hyps_of: dict[int, list[int]] = {}
    refs_of: dict[int, list[int]] = {}
    for i, j in page.admissible:
        hyps_of.setdefault(i, []).append(j)
        refs_of.setdefault(j, []).append(i)
    regions = page.ref_regions
    crossing = frozenset(
        j for j, refs in refs_of.items() if len({regions[i] for i in refs}) >= 2
    )
    return LineEvents(
        missed=frozenset(i for i in range(len(page.ref_lines)) if i not in hyps_of),
        split=frozenset(i for i, hyps in hyps_of.items() if len(hyps) >= 2),
        merged=frozenset(
            i for refs in refs_of.values() if len(refs) >= 2 for i in refs
        ),
        crossing=crossing,
        crossed=frozenset(
            i
            for i, hyps in hyps_of.items()
            if any(regions[k] != regions[i] for j in hyps for k in refs_of[j])
        ),
        spurious=frozenset(j for j in range(len(page.hyp_lines)) if j not in refs_of),
        touching=frozenset(refs_of),
        misplaced=_misplaced(page),
    )


def _misplaced(page: LinePageMatch) -> int:
    """Lignes appariées à déplacer pour que la sortie (ordre de son fichier)
    suive l'ordre de chaque région de la VT : ``n`` moins la plus longue
    sous-suite déjà dans l'ordre."""
    by_region: dict[str, list[tuple[int, int]]] = {}
    for i, j in page.pairs:
        by_region.setdefault(page.ref_regions[i], []).append((i, j))
    moved = 0
    for pairs in by_region.values():
        order = [j for _, j in sorted(pairs)]
        moved += len(order) - _longest_increasing(order)
    return moved


def _longest_increasing(values: list[int]) -> int:
    """Longueur de la plus longue sous-suite strictement croissante (patience)."""
    tails: list[int] = []
    for value in values:
        k = bisect_left(tails, value)
        tails[k : k + 1] = [value]
    return len(tails)


__all__ = ["LineEvents", "line_events"]
