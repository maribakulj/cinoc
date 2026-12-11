"""Attribution des erreurs de segmentation, **par région de la VT** (QC segmentation
Q8b, D-328) — couche 3.

Pour chaque région feuille de la VT qui porte des lignes localisées — ou, à défaut,
qui est elle-même localisée et porte du texte (une VT à régions seules, D-335) —, et
pour chaque pipeline, une ligne :

- son **texte** : les lignes de la sortie rangées dans la région qu'elles recouvrent
  le plus (la région : la boîte de ses lignes, ou la sienne si aucune ne l'est ; une
  ligne de la sortie sans géométrie se range par la boîte de sa région), comparées au
  texte de la VT (:func:`region_costs` ; c'est aussi ``reference_region_cer``,
  D-327) ;
- ses **erreurs de segmentation**, lues sur l'appariement des lignes (Q4) : lignes de
  la VT **manquées** (aucune candidate), **coupées** (≥ 2 candidates),
  **fusionnées** (une candidate partagée avec une autre ligne de la VT) et
  **traversantes** (une candidate qui touche une autre région de la VT : blocs ou
  colonnes fusionnés). Une région de la VT à régions seules n'a aucune ligne
  localisée : ses comptes de lignes sont nuls, ``lines`` compris — le grain ligne n'y
  est pas mesurable, seul son texte l'est.

Croiser la chaîne GG et la chaîne VV sur la même région donne le coût de chaque
type d'erreur ; le rapport (Q9) et les exports lisent ces lignes, ils ne recalculent
rien. Le texte de la sortie qui ne recouvre **aucune** région (dans les blocs de la
VT, mais entre ses régions) compte en insertions, sur une ligne sans région
(``region_id`` ``None``). Les lignes de la sortie hors des blocs de la VT ne sont
pas jugées (Q3).
"""

from __future__ import annotations

from dataclasses import dataclass

from cinoc.domain.layout import CanonicalLayout, Line, Region
from cinoc.evaluation.analysis import Analysis
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.line_matching import LinePageMatch, match_lines
from cinoc.evaluation.matching import Box, intersection
from cinoc.evaluation.metrics.text import _edit_distance
from cinoc.evaluation.qc_payloads import RegionAttribution, RegionAttributionPayload
from cinoc.evaluation.region_types import region_category
from cinoc.evaluation.regions import _JOIN
from cinoc.evaluation.structure_events import line_events


@dataclass(frozen=True)
class RegionCost:
    """Le texte d'une région de la VT dans une sortie : éditions et caractères."""

    region_id: str | None
    errors: int
    chars: int


def _region_boxes(page: LinePageMatch) -> dict[str, Box]:
    """La boîte englobante des lignes de chaque région de la VT ; celle de la région
    elle-même quand aucune de ses lignes n'est localisée."""
    boxes: dict[str, Box] = {}
    for region, (x0, y0, x1, y1) in zip(page.ref_regions, page.ref_boxes, strict=True):
        a = boxes.get(region)
        boxes[region] = (
            (x0, y0, x1, y1)
            if a is None
            else (min(a[0], x0), min(a[1], y0), max(a[2], x1), max(a[3], y1))
        )
    for text in page.ref_region_texts:
        boxes[text.region] = text.box
    return boxes


def _reference_texts(page: LinePageMatch) -> dict[str, str]:
    """Le texte de chaque région de la VT : ses lignes localisées, ou le sien."""
    lines: dict[str, list[str]] = {}
    for line, owner in zip(page.ref_lines, page.ref_regions, strict=True):
        lines.setdefault(owner, []).append(line.text)
    texts = {region: _JOIN.join(parts) for region, parts in lines.items()}
    texts.update((text.region, text.text) for text in page.ref_region_texts)
    return texts


def _area(box: Box) -> int:
    return (box[2] - box[0]) * (box[3] - box[1])


@dataclass(frozen=True)
class RegionPair:
    """Les deux textes que compare le CER par région : celui d'une région de la VT
    (ou d'un groupe) et celui de la sortie qui s'y range.

    ``lines`` : les lignes localisées de la VT dont ``reference`` est la jointure,
    dans son ordre ; vide si une région du groupe n'en a aucune. ``chars`` : les
    caractères des régions, sans leurs jointures — le dénominateur ne dépend pas
    des groupes que forme chaque sortie. ``region_id`` ``None`` : un texte de la
    sortie qui ne recouvre aucune région."""

    region_id: str | None
    reference: str
    hypothesis: str
    chars: int
    lines: tuple[Line, ...] = ()


def region_pairs(page: LinePageMatch, *, grouped: bool = False) -> list[RegionPair]:
    """Une :class:`RegionPair` par région de la VT, dans l'ordre de ses lignes, puis
    une sans région par texte de la sortie qui n'en recouvre aucune.

    ``grouped`` (``reference_group_cer``, D-338) : les régions de la VT qu'un même
    texte de la sortie recouvre — sa meilleure, et toute autre dont il couvre la
    moitié de l'aire au moins — forment un **groupe**, comparé d'un seul tenant
    (textes de la VT dans son ordre, de la sortie dans le sien) ; le coût porte
    l'``id`` de la première région du groupe. Un bloc plus gros que les régions de
    la VT n'y coûte que ce qu'il lit mal."""
    boxes = _region_boxes(page)
    references = _reference_texts(page)
    group = {region: region for region in boxes}

    def root(region: str) -> str:
        while group[region] != region:
            group[region] = group[group[region]]
            region = group[region]
        return region

    routed: list[tuple[str | None, str]] = []
    for text, box in page.hyp_texts:
        best, overlap = None, 0
        for region, region_box in boxes.items():
            if (shared := intersection(box, region_box)) > overlap:
                best, overlap = region, shared
        routed.append((best, text))
        if grouped and best is not None:
            for region, region_box in boxes.items():
                if 2 * intersection(box, region_box) >= _area(region_box):
                    group[root(region)] = root(best)
    members: dict[str, list[str]] = {}
    for region in boxes:
        members.setdefault(root(region), []).append(region)
    hyp_texts: dict[str, list[str]] = {head: [] for head in members}
    stray: list[RegionPair] = []
    for best, text in routed:
        if best is None:
            stray.append(RegionPair(None, "", text, 0))
        else:
            hyp_texts[root(best)].append(text)
    lines: dict[str, list[Line]] = {}
    for line, owner in zip(page.ref_lines, page.ref_regions, strict=True):
        lines.setdefault(owner, []).append(line)
    pairs = [
        RegionPair(
            regions[0],
            _JOIN.join(references[region] for region in regions),
            _JOIN.join(hyp_texts[head]),
            sum(len(references[region]) for region in regions),
            tuple(line for region in regions for line in lines[region])
            if all(region in lines for region in regions)
            else (),
        )
        for head, regions in members.items()
    ]
    return pairs + stray


def layout_pairs(context: DocContext, *, grouped: bool) -> tuple[RegionPair, ...]:
    """Les :func:`region_pairs` de toutes les pages de l'unité : ce que comparent
    ``reference_region_cer`` et ``reference_group_cer`` (D-416)."""
    if not isinstance(context.reference, CanonicalLayout) or not isinstance(
        context.hypothesis, CanonicalLayout
    ):
        return ()
    return tuple(
        pair
        for page in match_lines(context.reference, context.hypothesis)
        for pair in region_pairs(page, grouped=grouped)
    )


def region_costs(page: LinePageMatch, *, grouped: bool = False) -> list[RegionCost]:
    """Une :class:`RegionCost` par région de la VT (:func:`region_pairs`), et une
    dernière sans région pour le texte qui n'en recouvre aucune (s'il y en a)."""
    costs: list[RegionCost] = []
    stray = 0
    for pair in region_pairs(page, grouped=grouped):
        if pair.region_id is None:
            stray += len(pair.hypothesis)
            continue
        errors = _edit_distance(pair.reference, pair.hypothesis)
        costs.append(RegionCost(pair.region_id, errors, pair.chars))
    if stray:
        costs.append(RegionCost(None, stray, 0))
    return costs


def _segmentation_errors(page: LinePageMatch) -> dict[str, list[int]]:
    """Par région de la VT : ``[lignes, manquées, coupées, fusionnées,
    traversantes]``."""
    events = line_events(page)  # une seule définition (D-414)
    out: dict[str, list[int]] = {}
    for i, region in enumerate(page.ref_regions):
        row = out.setdefault(region, [0] * 5)
        row[0] += 1
        row[1] += i in events.missed
        row[2] += i in events.split
        row[3] += i in events.merged
        row[4] += i in events.crossed
    return out


def _region_types(regions: tuple[Region, ...]) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for region in regions:
        out[region.id] = region.region_type
        out.update(_region_types(region.regions))
    return out


class RegionAttributionCollector:
    """Accumule les lignes d'attribution de chaque (pipeline, document) ;
    ``build`` → :class:`RegionAttributionPayload`."""

    def __init__(self) -> None:
        self._rows: list[RegionAttribution] = []

    def observe(self, pipeline: str, context: DocContext) -> None:
        reference, hypothesis = context.reference, context.hypothesis
        if not isinstance(reference, CanonicalLayout) or not isinstance(
            hypothesis, CanonicalLayout
        ):
            return
        textless = context.layout_text_level == "absent"
        for rank, page in enumerate(match_lines(reference, hypothesis)):
            if not page.ref_lines and not page.ref_region_texts:
                continue
            types = _region_types(reference.pages[rank].regions)
            errors = _segmentation_errors(page)
            for cost in region_costs(page):
                counts = errors.get(cost.region_id or "", [0] * 5)
                self._rows.append(
                    RegionAttribution(
                        pipeline=pipeline,
                        document_id=context.document_id,
                        page=rank,
                        region_id=cost.region_id,
                        region_type=(
                            None
                            if cost.region_id is None
                            else region_category(types.get(cost.region_id))
                        ),
                        chars=cost.chars,
                        errors=None if textless else cost.errors,
                        lines=counts[0],
                        missed=counts[1],
                        split=counts[2],
                        merged=counts[3],
                        crossing=counts[4],
                    )
                )

    def build(self, view: str) -> Analysis | None:
        if not self._rows:
            return None
        rows = tuple(
            sorted(
                self._rows,
                key=lambda r: (
                    r.pipeline, r.document_id, r.page, r.region_id is None,
                    r.region_id or "",
                ),
            )
        )  # fmt: skip
        return Analysis(
            scope="corpus", view=view, payload=RegionAttributionPayload(rows=rows)
        )


__all__ = [
    "RegionAttributionCollector",
    "RegionCost",
    "RegionPair",
    "layout_pairs",
    "region_costs",
    "region_pairs",
]
