"""Les régions d'une mise en page, appariées page par page (K5) — couche 3.

C'est l'unique entrée des métriques de structure (détection, texte par région,
ordre de lecture, fusions et scissions) : elles lisent toutes le même
:class:`PageMatch`, produit par ``evaluation.matching``. L'unité d'appariement est
toute région **feuille** et toute région qui porte **elle-même** des lignes (un bloc
composé à texte propre : ``formats.layout_text.region_units``). Il se fait **page
par page** — la page *k* de la référence avec la page *k* de l'hypothèse —, jamais
sur des pages aplaties, et les identifiants de région n'y interviennent pas, sauf
pour les **paires héritées** (``inherited``, § 2.4 a, étape 1) : sous filiation
vérifiée, une région de l'hypothèse qui porte l'id d'une région de la vérité
terrain, **sur la même page, avec la même géométrie** (boîte et polygone égaux, en
entiers), toutes deux localisées, en est la même région — fixée avant toute
optimisation.

**Régions non localisées** (§ 2.4 d, quatrième complément). Une région sans
géométrie, d'aire nulle, ou sur une page sans repère (dimensions entières) n'est
**localisée** nulle part : elle est hors de **toutes** les métriques de structure
(ni paire, ni fp, ni fn, ni texte apparié, perdu ou inséré, ni relation), des deux
côtés, et :func:`localization` le dit (``unlocalized_reference`` /
``unlocalized_hypothesis``). Une page dont aucune région de référence n'est
localisée est hors des métriques ; si c'est le cas de toutes les pages, les
métriques sont ``not_applicable`` (niveau absent). Ainsi un layout identique à sa
vérité terrain n'a jamais d'erreur, et produire du texte non localisé n'est jamais
pire que ne rien produire (les vues texte, elles, comptent tout le texte).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from cinoc.domain.layout import CanonicalLayout, LayoutPage, Region
from cinoc.evaluation.matching import (
    Box,
    Candidate,
    common_factors,
    intersection,
    match,
    scale,
)
from cinoc.evaluation.result import Qualifier
from cinoc.formats._geometry import geometry_box
from cinoc.formats.layout_text import reading_sequence, region_units

#: Une région sans texte (aucune ligne) n'a pas de texte ; sinon ses lignes,
#: jointes par un saut de ligne.
_JOIN = "\n"


def region_text(region: Region) -> str | None:
    """Le texte propre d'une unité d'appariement, ``None`` si elle n'a aucune ligne."""
    if not region.lines:
        return None
    return _JOIN.join(line.text for line in region.lines)


@dataclass(frozen=True)
class PageMatch:
    """L'appariement de **une** page (référence et hypothèse de même rang), sur ses
    seules régions **localisées**.

    ``refs`` / ``hyps`` : leurs unités localisées, dans l'ordre déclaré ; ``pairs`` :
    ``(indice dans refs, indice dans hyps)``, triés ; ``ref_boxes`` / ``hyp_boxes`` :
    leurs boîtes dans le **repère commun** des deux pages. Une page sans vis-à-vis
    est une page vide : tout ce qu'elle porte reste sans paire.
    """

    ref_page: LayoutPage | None
    hyp_page: LayoutPage | None
    refs: tuple[Region, ...]
    hyps: tuple[Region, ...]
    pairs: tuple[tuple[int, int], ...]
    ref_boxes: tuple[Box, ...]
    hyp_boxes: tuple[Box, ...]

    @property
    def matched_refs(self) -> frozenset[int]:
        return frozenset(i for i, _ in self.pairs)

    @property
    def matched_hyps(self) -> frozenset[int]:
        return frozenset(j for _, j in self.pairs)


@dataclass(frozen=True)
class Localization:
    """Ce que la localisation a écarté d'un document : des unités de référence ou
    d'hypothèse non localisées, et si la référence a de quoi être mesurée
    (``measurable`` : elle n'a aucune unité, ou au moins une est localisée)."""

    reference: bool
    hypothesis: bool
    measurable: bool


@dataclass(frozen=True)
class _Unit:
    region: Region
    box: Box | None
    rank: int


def _size(page: LayoutPage | None) -> tuple[int, int] | None:
    if page is None or not page.width or not page.height:
        return None
    if page.width < 1 or page.height < 1:
        return None
    return page.width, page.height


def _frames(
    ref_size: tuple[int, int] | None, hyp_size: tuple[int, int] | None
) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
    """Les facteurs du repère commun des deux pages ; une page sans vis-à-vis
    exploitable garde le sien (rien ne s'y apparie, mais ses boîtes comptent)."""
    if ref_size is not None and hyp_size is not None:
        return common_factors(ref_size, hyp_size)
    return (
        (1, 1) if ref_size is not None else None,
        (1, 1) if hyp_size is not None else None,
    )


def _units(page: LayoutPage | None, factors: tuple[int, int] | None) -> list[_Unit]:
    """Les unités d'une page, dans l'ordre déclaré, avec leur boîte (``None`` : non
    localisée) et leur rang dans la linéarisation de lecture de la page."""
    if page is None:
        return []
    sequence, _ = reading_sequence(page)
    rank = {id(region): k for k, region in enumerate(sequence)}
    units = []
    for region in (unit for top in page.regions for unit in region_units(top)):
        box = None
        if factors is not None:
            box = scale(geometry_box(region.geometry), *factors)
            if box is not None and _aire(box) == 0:
                box = None
        units.append(_Unit(region, box, rank[id(region)]))
    return units


def _inherited_pairs(
    refs: Sequence[_Unit], hyps: Sequence[_Unit]
) -> list[tuple[int, int]]:
    """Les paires héritées d'une page : même id (unique de chaque côté), même
    géométrie (boîte **et** polygone égaux), localisées des deux côtés."""
    by_ref: dict[str, list[int]] = {}
    by_hyp: dict[str, list[int]] = {}
    for i, r in enumerate(refs):
        by_ref.setdefault(r.region.id, []).append(i)
    for j, h in enumerate(hyps):
        by_hyp.setdefault(h.region.id, []).append(j)
    pairs = []
    for rid, ris in by_ref.items():
        his = by_hyp.get(rid, [])
        if len(ris) != 1 or len(his) != 1:
            continue
        r, h = refs[ris[0]], hyps[his[0]]
        if r.region.geometry == h.region.geometry:
            pairs.append((ris[0], his[0]))
    return pairs


def _pages(
    reference: CanonicalLayout, hypothesis: CanonicalLayout
) -> list[tuple[LayoutPage | None, LayoutPage | None, list[_Unit], list[_Unit]]]:
    out = []
    for rank in range(max(len(reference.pages), len(hypothesis.pages))):
        ref_page = reference.pages[rank] if rank < len(reference.pages) else None
        hyp_page = hypothesis.pages[rank] if rank < len(hypothesis.pages) else None
        ref_f, hyp_f = _frames(_size(ref_page), _size(hyp_page))
        out.append(
            (ref_page, hyp_page, _units(ref_page, ref_f), _units(hyp_page, hyp_f))
        )
    return out


def localization(
    reference: CanonicalLayout, hypothesis: CanonicalLayout
) -> Localization:
    """Voir le module : ce qui est écarté, et si la référence est mesurable."""
    ref_lost = hyp_lost = False
    total = located = 0
    for _, _, refs, hyps in _pages(reference, hypothesis):
        ref_lost |= any(u.box is None for u in refs)
        hyp_lost |= any(u.box is None for u in hyps)
        total += len(refs)
        located += sum(u.box is not None for u in refs)
    return Localization(ref_lost, hyp_lost, measurable=total == 0 or located > 0)


def localization_qualifiers(
    reference: CanonicalLayout, hypothesis: CanonicalLayout
) -> tuple[Qualifier, ...]:
    """Les étiquettes que la localisation pose sur le ``MetricScore`` d'un document
    de structure (triées)."""
    lost = localization(reference, hypothesis)
    found: list[Qualifier] = []
    if lost.hypothesis:
        found.append("unlocalized_hypothesis")
    if lost.reference:
        found.append("unlocalized_reference")
    return tuple(found)


def match_pages(
    reference: CanonicalLayout, hypothesis: CanonicalLayout, *, inherited: bool
) -> list[PageMatch]:
    """Une :class:`PageMatch` par rang de page **mesurable** : une page dont la
    référence a des unités, aucune localisée, est écartée (voir le module)."""
    out: list[PageMatch] = []
    for ref_page, hyp_page, all_refs, all_hyps in _pages(reference, hypothesis):
        refs = [u for u in all_refs if u.box is not None]
        hyps = [u for u in all_hyps if u.box is not None]
        if all_refs and not refs:
            continue
        fixed = _inherited_pairs(refs, hyps) if inherited else []
        pairs = match(
            [Candidate(u.box, region_text(u.region), rank=u.rank) for u in refs],
            [Candidate(u.box, region_text(u.region), rank=u.rank) for u in hyps],
            fixed=fixed,
        )
        out.append(
            PageMatch(
                ref_page,
                hyp_page,
                tuple(u.region for u in refs),
                tuple(u.region for u in hyps),
                tuple(pairs),
                tuple(u.box for u in refs),  # type: ignore[misc]
                tuple(u.box for u in hyps),  # type: ignore[misc]
            )
        )
    return out


# --- relations hors bijection (§ 2.4 c, d) ----------------------------------


def relation_counts(pages: Sequence[PageMatch]) -> dict[str, tuple[int, int]]:
    """``(k, n)`` de ``region_ref_overlap``, ``region_merge_rate`` et
    ``region_split_rate``, page par page (définitions : § 2.4 d), sur les régions
    localisées."""
    overlap = overlap_n = merged = split = healthy_n = 0
    for page in pages:
        # Une boîte aux côtés inversés n'a pas d'aire utilisable : elle ne couvre
        # rien et ne se couvre par rien.
        refs = [(i, b) for i, b in enumerate(page.ref_boxes) if _aire(b) > 0]
        hyps = [b for b in page.hyp_boxes if _aire(b) > 0]
        crossing = {
            i
            for i, a in refs
            if any(k != i and intersection(a, b) > 0 for k, b in refs)
        }
        healthy = [(i, b) for i, b in refs if i not in crossing]
        overlap += len(crossing)
        overlap_n += len(refs)
        healthy_n += len(healthy)
        covered: set[int] = set()
        for d in hyps:
            under = [i for i, g in healthy if 2 * intersection(g, d) >= _aire(g)]
            if len(under) >= 2:
                covered.update(under)
        merged += len(covered)
        split += sum(
            1
            for _, g in healthy
            if sum(1 for d in hyps if 2 * intersection(g, d) >= _aire(d)) >= 2
        )
    return {
        "region_ref_overlap": (overlap, overlap_n),
        "region_merge_rate": (merged, healthy_n),
        "region_split_rate": (split, healthy_n),
    }


def _aire(box: Box) -> int:
    return (box[2] - box[0]) * (box[3] - box[1])


__all__ = [
    "Localization",
    "PageMatch",
    "localization",
    "localization_qualifiers",
    "match_pages",
    "region_text",
    "relation_counts",
]
