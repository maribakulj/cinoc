"""Les lignes d'une mise en page, appariées page par page (QC segmentation, Q4,
D-319) — couche 3.

L'entrée des métriques de segmentation **par ligne** (Q5) : elles lisent toutes le
même :class:`LinePageMatch`. Une page de la référence s'apparie à la page de même
rang de l'hypothèse, dans le repère commun des régions
(:func:`~cinoc.evaluation.regions.frame_factors` : une autre résolution ou une autre
unité y est neutre).

**Le moteur est l'appariement unique** (K5, :func:`~cinoc.evaluation.matching.match`),
avec ses critères et son départage — aucun identifiant n'intervient. Seule change
l'**admissibilité** (:func:`lines_admissible`) : deux lignes sont candidates quand
elles se recouvrent sur au moins la **moitié de la plus petite hauteur** et la
**moitié de la plus petite largeur**, en entiers. L'IoU de boîtes ne convient pas aux
lignes : la même ligne vaut une boîte large dans un ALTO Gallica et un polygone serré
chez un segmenteur, et l'épaisseur prêtée par la convention suffirait à les séparer.
Ce critère, lui, laisse voir ce qui compte :

- une ligne **coupée** : chaque morceau recouvre la ligne sur toute sa propre
  largeur — la ligne de référence a plusieurs candidats
  (:meth:`LinePageMatch.hyps_of`) ;
- deux lignes **fusionnées** (deux colonnes, ou deux lignes superposées en une
  boîte) : la ligne de l'hypothèse a plusieurs candidats
  (:meth:`LinePageMatch.refs_of`) ;
- deux lignes **voisines** qui se touchent ne se confondent pas : moins de la moitié
  d'une hauteur commune.

Une ligne sans géométrie (ou d'aire nulle) n'est appariée à rien et comptée à part
(``unlocalized_*``), comme les régions non localisées.

**La VT ne juge que l'intérieur de ses blocs** (Q3, D-320). Une VT de mise en page ne
transcrit pas toujours la page entière (marges, titre courant, folio, ornements) : une
ligne de la sortie qui tombe **hors de tout bloc localisé de la VT** n'y est ni juste
ni fausse. Elle sort de l'appariement et se compte à part (``outside_reference``).
Une ligne est dans les blocs quand la moitié au moins de son aire les recouvre. Une
VT sans aucun bloc localisé ne restreint rien : on ne sait pas ce qu'elle couvre.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from cinoc.domain.layout import CanonicalLayout, LayoutPage, Line, Region
from cinoc.evaluation.matching import Box, Candidate, intersection, match, scale
from cinoc.evaluation.regions import frame_factors
from cinoc.formats._geometry import geometry_box


def lines_admissible(a: Box, b: Box) -> bool:
    """Recouvrement ≥ moitié de la plus petite hauteur **et** de la plus petite
    largeur des deux boîtes (exact, en entiers)."""
    overlap_x = min(a[2], b[2]) - max(a[0], b[0])
    overlap_y = min(a[3], b[3]) - max(a[1], b[1])
    if overlap_x <= 0 or overlap_y <= 0:
        return False
    return 2 * overlap_y >= min(a[3] - a[1], b[3] - b[1]) and 2 * overlap_x >= min(
        a[2] - a[0], b[2] - b[0]
    )


@dataclass(frozen=True)
class LinePageMatch:
    """L'appariement des lignes de **une** page.

    ``ref_lines`` / ``hyp_lines`` : les lignes localisées, dans l'ordre de leur page ;
    ``ref_boxes`` / ``hyp_boxes`` : leurs boîtes dans le repère commun ;
    ``ref_regions`` : l'id de la région de la référence qui porte chaque ligne ;
    ``pairs`` : la bijection (indices) ; ``admissible`` : **toutes** les paires
    candidates, d'où se lisent coupures et fusions."""

    ref_lines: tuple[Line, ...]
    hyp_lines: tuple[Line, ...]
    ref_boxes: tuple[Box, ...]
    hyp_boxes: tuple[Box, ...]
    ref_regions: tuple[str, ...]
    pairs: tuple[tuple[int, int], ...]
    admissible: tuple[tuple[int, int], ...]
    unlocalized_reference: int
    unlocalized_hypothesis: int
    #: Lignes localisées de la sortie hors de tout bloc de la VT (voir le module).
    outside_reference: int = 0
    #: Hauteur moyenne de la ligne de base de chaque ligne, dans le repère commun
    #: (arrondie à l'entier inférieur) ; ``None`` : la ligne n'en déclare pas.
    ref_baselines: tuple[int | None, ...] = ()
    hyp_baselines: tuple[int | None, ...] = ()

    def hyps_of(self, ref: int) -> tuple[int, ...]:
        """Les lignes de l'hypothèse candidates pour la ligne de référence ``ref``."""
        return tuple(j for i, j in self.admissible if i == ref)

    def refs_of(self, hyp: int) -> tuple[int, ...]:
        """Les lignes de la référence candidates pour la ligne d'hypothèse ``hyp``."""
        return tuple(i for i, j in self.admissible if j == hyp)


def _lines(regions: tuple[Region, ...]) -> Iterator[tuple[Line, str]]:
    """Toutes les lignes, avec l'id de la région qui les porte, en descendant."""
    for region in regions:
        for line in region.lines:
            yield line, region.id
        yield from _lines(region.regions)


def _blocks(regions: tuple[Region, ...], factors: tuple[int, int]) -> Iterator[Box]:
    """Les boîtes des régions **feuilles** localisées, dans le repère commun."""
    for region in regions:
        if region.regions:
            yield from _blocks(region.regions, factors)
        elif (box := scale(geometry_box(region.geometry), *factors)) is not None:
            yield box


def _inside(box: Box, blocks: list[Box]) -> bool:
    """La moitié au moins de l'aire de ``box`` recouvre les blocs."""
    area = (box[2] - box[0]) * (box[3] - box[1])
    return 2 * sum(intersection(box, block) for block in blocks) >= area


def baseline_height(line: Line, factors: tuple[int, int]) -> int | None:
    """Hauteur moyenne de la ligne de base de ``line`` dans le repère commun ;
    ``None`` si elle n'en déclare pas."""
    if not line.baseline:
        return None
    return sum(y for _, y in line.baseline) * factors[1] // len(line.baseline)


def _located(
    page: LayoutPage | None, factors: tuple[int, int] | None
) -> tuple[list[tuple[Line, str, Box]], int]:
    """Les lignes localisées (ligne, région, boîte), et le nombre des autres."""
    if page is None:
        return [], 0
    located: list[tuple[Line, str, Box]] = []
    lost = 0
    for line, region in _lines(page.regions):
        box = None
        if factors is not None:
            box = scale(geometry_box(line.geometry), *factors)
        if box is None or box[2] <= box[0] or box[3] <= box[1]:
            lost += 1
            continue
        located.append((line, region, box))
    return located, lost


def match_lines(
    reference: CanonicalLayout, hypothesis: CanonicalLayout
) -> list[LinePageMatch]:
    """Une :class:`LinePageMatch` par rang de page (voir le module)."""
    out: list[LinePageMatch] = []
    for rank in range(max(len(reference.pages), len(hypothesis.pages))):
        ref_page = reference.pages[rank] if rank < len(reference.pages) else None
        hyp_page = hypothesis.pages[rank] if rank < len(hypothesis.pages) else None
        ref_f, hyp_f = frame_factors(ref_page, hyp_page)
        refs, ref_lost = _located(ref_page, ref_f)
        hyps, hyp_lost = _located(hyp_page, hyp_f)
        blocks = (
            list(_blocks(ref_page.regions, ref_f))
            if ref_page is not None and ref_f is not None
            else []
        )
        outside = 0
        if blocks:
            kept = [h for h in hyps if _inside(h[2], blocks)]
            outside, hyps = len(hyps) - len(kept), kept
        ref_c = [Candidate(b, line.text, rank=k) for k, (line, _, b) in enumerate(refs)]
        hyp_c = [Candidate(b, line.text, rank=k) for k, (line, _, b) in enumerate(hyps)]
        pairs = match(ref_c, hyp_c, admissible=lines_admissible)
        admissible = tuple(
            (i, j)
            for i, (_, _, a) in enumerate(refs)
            for j, (_, _, b) in enumerate(hyps)
            if lines_admissible(a, b)
        )
        out.append(
            LinePageMatch(
                ref_lines=tuple(line for line, _, _ in refs),
                hyp_lines=tuple(line for line, _, _ in hyps),
                ref_boxes=tuple(b for _, _, b in refs),
                hyp_boxes=tuple(b for _, _, b in hyps),
                ref_regions=tuple(region for _, region, _ in refs),
                pairs=tuple(pairs),
                admissible=admissible,
                unlocalized_reference=ref_lost,
                unlocalized_hypothesis=hyp_lost,
                outside_reference=outside,
                ref_baselines=tuple(
                    baseline_height(line, ref_f) if ref_f else None
                    for line, _, _ in refs
                ),
                hyp_baselines=tuple(
                    baseline_height(line, hyp_f) if hyp_f else None
                    for line, _, _ in hyps
                ),
            )
        )
    return out


__all__ = ["LinePageMatch", "baseline_height", "lines_admissible", "match_lines"]
