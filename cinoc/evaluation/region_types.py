"""Régions de la VT manquées, **par type** de région (QC segmentation Q5c, D-326) —
couche 3.

Le contrôle qualité doit distinguer une colonne de texte oubliée par un vieux moteur
d'une publicité qu'un annotateur a sciemment écartée : les deux sont des régions de
la VT sans vis-à-vis, elles ne pèsent pas pareil dans le tri.

**Le type n'est jamais deviné** : c'est celui que la VT déclare (ALTO ``TYPE`` ou
``TAGREFS`` → ``OtherTag``, PAGE ``@type``), lu par les lecteurs de la couche 2.
Les vocabulaires diffèrent (SegmOnto ``RunningTitleZone``, PAGE ``header``…) : ils
sont ramenés ici à un **vocabulaire commun** (:data:`CATEGORIES`). Une région sans
type est « ``untyped`` » ; un bloc ALTO sans type déclaré est lu ``text`` par la
couche 2 et reste « ``text`` » (texte, sans précision) — jamais « texte principal ».

Par type et par pipeline : les régions feuilles localisées de la VT, celles **sans
paire** dans la bijection (``region_detection``), celles **non couvertes** (moins de
la moitié de leur aire sous une région de la sortie : le bloc oublié — une région
fusionnée avec sa voisine est sans paire mais couverte), et leurs caractères. Les
zones exclues de la VT (Q3b) sont déjà retirées des deux côtés.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from cinoc.domain.layout import CanonicalLayout
from cinoc.evaluation.analysis import Analysis
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.matching import intersection
from cinoc.evaluation.qc_payloads import RegionTypeCounts, RegionTypesPayload
from cinoc.evaluation.regions import match_pages, region_text

#: Le vocabulaire commun, dans l'ordre où le rapport le présente.
CATEGORIES: tuple[str, ...] = (
    "main_text",
    "text",
    "title",
    "running_title",
    "page_number",
    "note",
    "caption",
    "signature",
    "table",
    "illustration",
    "separator",
    "decoration",
    "advertisement",
    "other",
    "untyped",
)

#: Étiquette déclarée (minuscules, lettres et chiffres, sans suffixe ``zone`` ni
#: sous-type) → catégorie. SegmOnto, PAGE 2019 (dont le nom d'élément d'une région
#: non textuelle sans ``@type``, ``ImageRegion``…), ALTO, et les variantes vues dans
#: les VT d'ArGiMi.
_LABELS: Mapping[str, str] = {
    **dict.fromkeys(("main", "paragraph", "column", "body"), "main_text"),
    "text": "text",
    **dict.fromkeys(("title", "heading", "titlepage", "header1"), "title"),
    **dict.fromkeys(("runningtitle", "runninghead", "header"), "running_title"),
    **dict.fromkeys(("numbering", "pagenumber", "folio"), "page_number"),
    **dict.fromkeys(
        ("margintext", "marginalia", "footnote", "endnote", "note"), "note"
    ),
    "caption": "caption",
    **dict.fromkeys(
        ("signatures", "signature", "signaturemark", "quiremarks", "catchword"),
        "signature",
    ),
    **dict.fromkeys(("table", "tableregion"), "table"),
    **dict.fromkeys(
        (
            "illustration", "graphic", "graphical", "image", "figure", "picture",
            "imageregion", "graphicregion", "chartregion", "linedrawing", "chart",
        ),
        "illustration",
    ),  # fmt: skip
    "separator": "separator",
    **dict.fromkeys(("decoration", "dropcapital", "ornament"), "decoration"),
    **dict.fromkeys(("advertisement", "advert", "publicite", "ad"), "advertisement"),
}

_NOT_ALNUM = re.compile(r"[^a-z0-9]+")
_NUMBERED = re.compile(r"^(title|heading)\d+$")


#: Catégories **sans texte à lire** : une région que sa source déclare ainsi n'est
#: pas envoyée à un lecteur par le fan-out (``pipeline.fanout``).
TEXTLESS: frozenset[str] = frozenset({"illustration", "separator"})


def region_category(declared: str | None) -> str:
    """La catégorie commune d'un type déclaré (voir le module). Un nom d'élément
    PAGE (``ImageRegion``, ``SeparatorRegion``) se lit comme son type :
    ``layout_map`` le prête à la région générique qui n'en déclare pas."""
    if not declared or not declared.strip():
        return "untyped"
    head = re.split(r"[:#]", declared.strip(), maxsplit=1)[0]
    key = _NOT_ALNUM.sub("", head.lower())
    for suffix in ("zone", "region"):
        if key.endswith(suffix) and key != suffix:
            key = key[: -len(suffix)]
    if _NUMBERED.match(key):
        return "title"
    return _LABELS.get(key, "other")


class RegionTypesCollector:
    """Accumule, par (pipeline, catégorie), les régions de la VT et ce que la sortie
    en manque ; ``build`` → :class:`RegionTypesPayload`."""

    def __init__(self) -> None:
        self._counts: dict[tuple[str, str], list[int]] = {}

    def observe(self, pipeline: str, context: DocContext) -> None:
        reference, hypothesis = context.reference, context.hypothesis
        if not isinstance(reference, CanonicalLayout) or not isinstance(
            hypothesis, CanonicalLayout
        ):
            return
        for page in match_pages(reference, hypothesis, inherited=context.inherited):
            paired = {i for i, _ in page.pairs}
            for i, (region, box) in enumerate(
                zip(page.refs, page.ref_boxes, strict=True)
            ):
                area = (box[2] - box[0]) * (box[3] - box[1])
                covered = sum(intersection(box, other) for other in page.hyp_boxes)
                uncovered = 2 * covered < area
                chars = len(region_text(region) or "")
                row = self._counts.setdefault(
                    (pipeline, region_category(region.region_type)), [0] * 5
                )
                row[0] += 1
                row[1] += i not in paired
                row[2] += uncovered
                row[3] += chars
                row[4] += chars if uncovered else 0

    def build(self, view: str) -> Analysis | None:
        if not self._counts:
            return None
        order = {category: k for k, category in enumerate(CATEGORIES)}
        rows = tuple(
            RegionTypeCounts(
                pipeline=pipeline,
                region_type=category,
                regions=n[0],
                unpaired=n[1],
                uncovered=n[2],
                chars=n[3],
                uncovered_chars=n[4],
            )
            for (pipeline, category), n in sorted(
                self._counts.items(), key=lambda kv: (kv[0][0], order[kv[0][1]])
            )
        )
        return Analysis(
            scope="corpus", view=view, payload=RegionTypesPayload(rows=rows)
        )


__all__ = ["CATEGORIES", "TEXTLESS", "RegionTypesCollector", "region_category"]
