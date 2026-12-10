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

**Le texte localisé par sa région** (D-335). Une ligne sans géométrie n'est pas pour
autant sans lieu quand sa **région** est localisée : une VT à régions seules (PAGE dont
le ``TextEquiv`` est porté par la région, IMPACT, presse OLR) ou la sortie d'un
lecteur de bloc qui ne rend que du texte (un VLM, sous le fan-out). Ce texte n'entre
dans aucun appariement de lignes — il n'a pas de ligne à apparier —, mais il se
**range** par la boîte de sa région, là où le coût par région de la VT
(``region_attribution``) le lit : ``ref_region_texts`` pour une région de la VT dont
aucune ligne n'est localisée, ``hyp_texts`` pour tout le texte de la sortie, dans
l'ordre de la page, chacun avec la boîte qui le range.

**La VT ne juge que l'intérieur de ses blocs** (Q3, D-320). Une VT de mise en page ne
transcrit pas toujours la page entière (marges, titre courant, folio, ornements) : une
ligne de la sortie qui tombe **hors de tout bloc localisé de la VT** n'y est ni juste
ni fausse. Elle sort de l'appariement et se compte à part (``outside_reference``).
Une ligne est dans les blocs quand la moitié au moins de son aire les recouvre. Une
VT sans aucun bloc localisé ne restreint rien : on ne sait pas ce qu'elle couvre.

**Un bloc que la VT délimite sans le transcrire ne juge pas non plus** (D-341) : un
tableau de cours de Bourse dont seul le contour est saisi porte du texte, que la VT
tait. Une sortie qui le lit n'invente rien ; elle se compte à part de la même façon.
La règle ne vaut que dans une page que la VT transcrit ailleurs, et jamais pour les
types sans texte (:data:`~cinoc.evaluation.region_types.TEXTLESS`) : du texte lu dans
une illustration reste du bruit.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from cinoc.domain.layout import CanonicalLayout, Geometry, LayoutPage, Line, Region
from cinoc.evaluation.matching import Box, Candidate, intersection, match, scale
from cinoc.evaluation.region_types import TEXTLESS, region_category
from cinoc.evaluation.regions import _JOIN, frame_factors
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
class RegionText:
    """Le texte d'une région **localisée** dont aucune ligne ne l'est, rangé par la
    boîte de la région (dans le repère commun)."""

    region: str
    box: Box
    text: str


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
    #: Lignes localisées de la sortie que la VT ne juge pas : hors de tout bloc, ou
    #: dans un bloc qu'elle ne transcrit pas (voir le module).
    outside_reference: int = 0
    #: Hauteur moyenne de la ligne de base de chaque ligne, dans le repère commun
    #: (arrondie à l'entier inférieur) ; ``None`` : la ligne n'en déclare pas.
    ref_baselines: tuple[int | None, ...] = ()
    hyp_baselines: tuple[int | None, ...] = ()
    #: Les régions localisées de la VT dont aucune ligne ne l'est (voir le module).
    ref_region_texts: tuple[RegionText, ...] = ()
    #: Le texte de la sortie dans l'ordre de la page, chacun avec la boîte qui le
    #: range : la sienne pour une ligne localisée, celle de sa région pour une
    #: ligne qui n'en a pas ; restreint aux blocs de la VT comme les lignes.
    hyp_texts: tuple[tuple[str, Box], ...] = ()

    def hyps_of(self, ref: int) -> tuple[int, ...]:
        """Les lignes de l'hypothèse candidates pour la ligne de référence ``ref``."""
        return tuple(j for i, j in self.admissible if i == ref)

    def refs_of(self, hyp: int) -> tuple[int, ...]:
        """Les lignes de la référence candidates pour la ligne d'hypothèse ``hyp``."""
        return tuple(i for i, j in self.admissible if j == hyp)


def _carriers(regions: tuple[Region, ...]) -> Iterator[Region]:
    """Les régions, dans l'ordre de la page, chacune avant ses sous-régions."""
    for region in regions:
        yield region
        yield from _carriers(region.regions)


def _box(geometry: Geometry | None, factors: tuple[int, int] | None) -> Box | None:
    """La boîte de ``geometry`` dans le repère commun, ``None`` si elle n'en a pas
    (ou d'aire nulle)."""
    if factors is None:
        return None
    box = scale(geometry_box(geometry), *factors)
    if box is None or box[2] <= box[0] or box[3] <= box[1]:
        return None
    return box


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


def _untranscribed(page: LayoutPage, factors: tuple[int, int]) -> list[Box]:
    """Les boîtes des régions feuilles que la VT délimite sans les transcrire (voir
    le module) ; aucune si elle ne transcrit rien dans la page."""
    regions = list(_carriers(page.regions))
    if not any(line.text.strip() for region in regions for line in region.lines):
        return []
    return [
        box
        for region in regions
        if not region.regions
        and not region.lines
        and region_category(region.region_type) not in TEXTLESS
        and (box := _box(region.geometry, factors)) is not None
    ]


def _judged(
    box: Box, blocks: list[Box], silent: list[Box], transcribed: list[Box]
) -> bool:
    """Faux si ``box`` est hors des ``blocks`` de la VT, ou pour moitié au moins dans
    ceux qu'elle ne transcrit pas (``silent``) — sauf si elle l'est autant dans du
    texte transcrit, ou en recouvre une région (la moitié de son aire) : un bloc qui
    mêle les deux reste jugé."""
    if not _inside(box, blocks):
        return False
    if not silent or not _inside(box, silent):
        return True
    return _inside(box, transcribed) or any(
        2 * intersection(box, t) >= (t[2] - t[0]) * (t[3] - t[1]) for t in transcribed
    )


def baseline_height(line: Line, factors: tuple[int, int]) -> int | None:
    """Hauteur moyenne de la ligne de base de ``line`` dans le repère commun ;
    ``None`` si elle n'en déclare pas."""
    if not line.baseline:
        return None
    return sum(y for _, y in line.baseline) * factors[1] // len(line.baseline)


@dataclass
class _Side:
    """Ce qu'une page apporte à l'appariement : ses lignes localisées (ligne, région,
    boîte), le nombre des autres, son texte rangé (texte, boîte) et les régions
    localisées dont aucune ligne ne l'est."""

    located: list[tuple[Line, str, Box]]
    lost: int
    routed: list[tuple[str, Box]]
    region_texts: list[RegionText]


def _located(page: LayoutPage | None, factors: tuple[int, int] | None) -> _Side:
    """Les lignes de ``page`` et son texte rangé (voir :class:`_Side`)."""
    side = _Side([], 0, [], [])
    if page is None:
        return side
    for region in _carriers(page.regions):
        region_box = _box(region.geometry, factors)
        own = 0
        for line in region.lines:
            box = _box(line.geometry, factors)
            if box is None:
                side.lost += 1
                if region_box is not None:
                    side.routed.append((line.text, region_box))
                continue
            own += 1
            side.located.append((line, region.id, box))
            side.routed.append((line.text, box))
        if region_box is not None and region.lines and not own:
            text = _JOIN.join(line.text for line in region.lines)
            side.region_texts.append(RegionText(region.id, region_box, text))
    return side


def match_lines(
    reference: CanonicalLayout, hypothesis: CanonicalLayout
) -> list[LinePageMatch]:
    """Une :class:`LinePageMatch` par rang de page (voir le module)."""
    out: list[LinePageMatch] = []
    for rank in range(max(len(reference.pages), len(hypothesis.pages))):
        ref_page = reference.pages[rank] if rank < len(reference.pages) else None
        hyp_page = hypothesis.pages[rank] if rank < len(hypothesis.pages) else None
        ref_f, hyp_f = frame_factors(ref_page, hyp_page)
        ref_side, hyp_side = _located(ref_page, ref_f), _located(hyp_page, hyp_f)
        refs, hyps, routed = ref_side.located, hyp_side.located, hyp_side.routed
        blocks = (
            list(_blocks(ref_page.regions, ref_f))
            if ref_page is not None and ref_f is not None
            else []
        )
        outside = 0
        if blocks:
            assert ref_page is not None and ref_f is not None
            silent = _untranscribed(ref_page, ref_f)
            transcribed = [box for _, _, box in refs]
            transcribed += [text.box for text in ref_side.region_texts]
            kept = [h for h in hyps if _judged(h[2], blocks, silent, transcribed)]
            outside, hyps = len(hyps) - len(kept), kept
            routed = [r for r in routed if _judged(r[1], blocks, silent, transcribed)]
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
                unlocalized_reference=ref_side.lost,
                unlocalized_hypothesis=hyp_side.lost,
                outside_reference=outside,
                ref_baselines=tuple(
                    baseline_height(line, ref_f) if ref_f else None
                    for line, _, _ in refs
                ),
                hyp_baselines=tuple(
                    baseline_height(line, hyp_f) if hyp_f else None
                    for line, _, _ in hyps
                ),
                ref_region_texts=tuple(ref_side.region_texts),
                hyp_texts=tuple(routed),
            )
        )
    return out


__all__ = [
    "LinePageMatch",
    "RegionText",
    "baseline_height",
    "lines_admissible",
    "match_lines",
]
