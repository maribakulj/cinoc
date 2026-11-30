"""Les régions d'une mise en page, appariées page par page (K5) — couche 3.

C'est l'unique entrée des métriques de structure (détection, texte par région,
ordre de lecture, fusions et scissions) : elles lisent toutes le même
:class:`PageMatch`, produit par ``evaluation.matching``. L'appariement porte sur
les régions **feuilles** (``LayoutPage.leaf_regions``) : un bloc composé n'est
pas une unité d'appariement. Il se fait **page par page** — la page *k* de la
référence avec la page *k* de l'hypothèse —, jamais sur des pages aplaties, et
les identifiants de région n'y interviennent pas, sauf pour les **paires
héritées** (``inherited``, § 2.4 a, étape 1) : sous filiation vérifiée, une
région de l'hypothèse qui porte l'id d'une région de la vérité terrain, **sur la
même page, avec la même géométrie** (boîte et polygone égaux, en entiers), en est
la même région — fixée avant toute optimisation.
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
from cinoc.formats._geometry import geometry_box

#: Une région sans texte (aucune ligne) n'a pas de texte ; sinon ses lignes,
#: jointes par un saut de ligne.
_JOIN = "\n"


def region_text(region: Region) -> str | None:
    """Le texte d'une région feuille, ``None`` si elle n'a aucune ligne."""
    if not region.lines:
        return None
    return _JOIN.join(line.text for line in region.lines)


@dataclass(frozen=True)
class PageMatch:
    """L'appariement de **une** page (référence et hypothèse de même rang).

    ``refs`` / ``hyps`` : leurs régions feuilles, dans l'ordre déclaré ;
    ``pairs`` : ``(indice dans refs, indice dans hyps)``, triés ; ``ref_boxes`` /
    ``hyp_boxes`` : les boîtes **dans le repère commun** des deux pages
    (``None`` : sans géométrie exploitable). Une page sans vis-à-vis est une page
    vide : tout ce qu'elle porte reste sans paire.
    """

    ref_page: LayoutPage | None
    hyp_page: LayoutPage | None
    refs: tuple[Region, ...]
    hyps: tuple[Region, ...]
    pairs: tuple[tuple[int, int], ...]
    ref_boxes: tuple[Box | None, ...]
    hyp_boxes: tuple[Box | None, ...]

    @property
    def matched_refs(self) -> frozenset[int]:
        return frozenset(i for i, _ in self.pairs)

    @property
    def matched_hyps(self) -> frozenset[int]:
        return frozenset(j for _, j in self.pairs)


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


def _boxes(
    regions: tuple[Region, ...], factors: tuple[int, int] | None
) -> tuple[Box | None, ...]:
    if factors is None:
        return tuple(None for _ in regions)
    return tuple(scale(geometry_box(r.geometry), *factors) for r in regions)


def _inherited_pairs(
    refs: tuple[Region, ...], hyps: tuple[Region, ...]
) -> list[tuple[int, int]]:
    """Les paires héritées d'une page : même id (unique de chaque côté), même
    géométrie (boîte **et** polygone égaux), géométrie présente."""
    by_ref: dict[str, list[int]] = {}
    by_hyp: dict[str, list[int]] = {}
    for i, r in enumerate(refs):
        by_ref.setdefault(r.id, []).append(i)
    for j, h in enumerate(hyps):
        by_hyp.setdefault(h.id, []).append(j)
    pairs = []
    for rid, ris in by_ref.items():
        his = by_hyp.get(rid, [])
        if len(ris) != 1 or len(his) != 1:
            continue
        geometry = refs[ris[0]].geometry
        if geometry is not None and geometry == hyps[his[0]].geometry:
            pairs.append((ris[0], his[0]))
    return pairs


def match_pages(
    reference: CanonicalLayout, hypothesis: CanonicalLayout, *, inherited: bool
) -> list[PageMatch]:
    """Une :class:`PageMatch` par rang de page (le plus grand des deux documents)."""
    out: list[PageMatch] = []
    for rank in range(max(len(reference.pages), len(hypothesis.pages))):
        ref_page = reference.pages[rank] if rank < len(reference.pages) else None
        hyp_page = hypothesis.pages[rank] if rank < len(hypothesis.pages) else None
        refs = ref_page.leaf_regions() if ref_page is not None else ()
        hyps = hyp_page.leaf_regions() if hyp_page is not None else ()
        ref_f, hyp_f = _frames(_size(ref_page), _size(hyp_page))
        ref_boxes, hyp_boxes = _boxes(refs, ref_f), _boxes(hyps, hyp_f)
        fixed = _inherited_pairs(refs, hyps) if inherited else []
        ref_items = [
            Candidate(b, region_text(r)) for b, r in zip(ref_boxes, refs, strict=True)
        ]
        hyp_items = [
            Candidate(b, region_text(h)) for b, h in zip(hyp_boxes, hyps, strict=True)
        ]
        pairs = match(ref_items, hyp_items, fixed=fixed)
        out.append(
            PageMatch(
                ref_page, hyp_page, refs, hyps, tuple(pairs), ref_boxes, hyp_boxes
            )
        )
    return out


# --- relations hors bijection (§ 2.4 c, d) ----------------------------------


def relation_counts(pages: Sequence[PageMatch]) -> dict[str, tuple[int, int]]:
    """``(k, n)`` de ``region_ref_overlap``, ``region_merge_rate`` et
    ``region_split_rate``, page par page (définitions : § 2.4 d). Une région sans
    géométrie, ou d'aire nulle, n'est ni dans k ni dans n."""
    overlap = overlap_n = merged = split = healthy_n = 0
    for page in pages:
        refs = [
            (i, b) for i, b in enumerate(page.ref_boxes) if b is not None and _solid(b)
        ]
        hyps = [b for b in page.hyp_boxes if b is not None and _solid(b)]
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


def _solid(box: Box) -> bool:
    return _aire(box) > 0


__all__ = [
    "PageMatch",
    "match_pages",
    "region_text",
    "relation_counts",
]
