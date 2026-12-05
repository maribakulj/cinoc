"""Métriques de segmentation **par ligne** (QC segmentation, Q5, D-319) — couche 3.

Elles lisent toutes le même appariement de lignes
(:func:`~cinoc.evaluation.line_matching.match_lines` : le moteur unique, avec
l'admissibilité des lignes), page par page, et rendent une **statistique
suffisante** (K1). Ce sont des **diagnostics** de segmentation : la décision
« garder ou resegmenter » se prend sur le coût en CER à reconnaisseur constant
(plan § 1.3), pas sur leur géométrie.

- ``line_detection`` : F1 des lignes appariées (bijection).
- ``line_split_rate`` : part des lignes de la VT qui ont **plusieurs** lignes
  d'hypothèse candidates — coupées.
- ``line_merge_rate`` : part des lignes de la VT candidates d'une ligne d'hypothèse
  qui en a **plusieurs** — fusionnées (deux colonnes, ou deux lignes en une boîte).
- ``line_missed_char_rate`` : part des **caractères** de la VT portés par des lignes
  qu'**aucune** ligne d'hypothèse ne touche — le texte que la segmentation perd.
- ``line_spurious_rate`` : part des lignes d'hypothèse qu'aucune ligne de la VT ne
  touche — bruit, ornement, illustration lue comme une ligne.
- ``line_cross_region_rate`` : part des lignes d'hypothèse candidates de lignes de
  **plusieurs régions** de la VT — des colonnes ou des blocs traversés.
- ``line_outside_reference_rate`` : part des lignes d'hypothèse **hors de tout bloc**
  de la VT, que les autres métriques ne jugent pas (Q3, D-320) — ce que la VT ne
  couvre pas, montré au lieu d'être compté en trop ou passé sous silence.

Convention métier (CLAUDE.md §3) : **niveau absent → non applicable (``None``)** —
aucune ligne localisée dans la VT.
"""

from __future__ import annotations

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.evaluation import MetricCategory, MetricUnit
from cinoc.domain.layout import CanonicalLayout
from cinoc.evaluation import statistics as st
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.line_matching import LinePageMatch, match_lines
from cinoc.evaluation.metric import DocumentMetric, document_metric
from cinoc.evaluation.statistics import MatchCounts, Proportion

_LAYOUTS = (ArtifactType.LAYOUT, ArtifactType.LAYOUT)
_TAGS = frozenset({"structure", "layout", "geometry", "segmentation", "lines"})


def _pages(ctx: DocContext) -> list[LinePageMatch] | None:
    """L'appariement des lignes, ou ``None`` si la VT n'a aucune ligne localisée."""
    if not isinstance(ctx.reference, CanonicalLayout) or not isinstance(
        ctx.hypothesis, CanonicalLayout
    ):
        raise EvaluationError(
            "métrique de lignes : reference et hypothesis doivent être des "
            "CanonicalLayout."
        )
    pages = match_lines(ctx.reference, ctx.hypothesis)
    if not any(page.ref_lines for page in pages):
        return None
    return pages


@document_metric(
    name="line_detection",
    structure=True,
    segmentation=True,
    finalize=st.f1,
    input_types=_LAYOUTS,
    category=MetricCategory.ADAPTED,
    unit=MetricUnit.LINE,
    description=(
        "F1 des lignes appariées, page par page (recouvrement ≥ moitié de la plus "
        "petite hauteur et de la plus petite largeur)."
    ),
    higher_is_better=True,
    tags=_TAGS | {"detection"},
)
def line_detection(ctx: DocContext) -> MatchCounts | None:
    if (pages := _pages(ctx)) is None:
        return None
    tp = sum(len(page.pairs) for page in pages)
    return MatchCounts(
        tp=tp,
        fp=sum(len(page.hyp_lines) for page in pages) - tp,
        fn=sum(len(page.ref_lines) for page in pages) - tp,
    )


def _split(page: LinePageMatch) -> tuple[int, int]:
    return sum(len(page.hyps_of(i)) >= 2 for i in range(len(page.ref_lines))), len(
        page.ref_lines
    )


def _merge(page: LinePageMatch) -> tuple[int, int]:
    merged = {
        i
        for j in range(len(page.hyp_lines))
        if len(refs := page.refs_of(j)) >= 2
        for i in refs
    }
    return len(merged), len(page.ref_lines)


def _missed(page: LinePageMatch) -> tuple[int, int]:
    touched = {i for i, _ in page.admissible}
    lengths = [len(line.text) for line in page.ref_lines]
    missed = sum(n for i, n in enumerate(lengths) if i not in touched)
    return missed, sum(lengths)


def _spurious(page: LinePageMatch) -> tuple[int, int]:
    touched = {j for _, j in page.admissible}
    return len(page.hyp_lines) - len(touched), len(page.hyp_lines)


def _outside(page: LinePageMatch) -> tuple[int, int]:
    return page.outside_reference, page.outside_reference + len(page.hyp_lines)


def _cross(page: LinePageMatch) -> tuple[int, int]:
    regions = [
        {page.ref_regions[i] for i in page.refs_of(j)}
        for j in range(len(page.hyp_lines))
    ]
    return sum(len(r) >= 2 for r in regions), sum(bool(r) for r in regions)


#: ``nom → (dénominateur fixé par la VT ?, comptage par page, unité, fiche)``. Un
#: dénominateur d'hypothèse (lignes de la sortie) n'a ni termes de micro ni macro
#: publié : la sortie fixerait elle-même ce qu'on divise (``DocumentMetric.terms``).
_RELATIONS = {
    "line_split_rate": (
        True,
        _split,
        MetricUnit.LINE,
        "Part des lignes de la vérité terrain coupées : plusieurs lignes de la "
        "sortie en sont candidates.",
    ),
    "line_merge_rate": (
        True,
        _merge,
        MetricUnit.LINE,
        "Part des lignes de la vérité terrain fusionnées : une ligne de la sortie "
        "est candidate de plusieurs d'entre elles.",
    ),
    "line_missed_char_rate": (
        True,
        _missed,
        MetricUnit.CHARACTER,
        "Part des caractères de la vérité terrain portés par des lignes qu'aucune "
        "ligne de la sortie ne touche : le texte que la segmentation perd.",
    ),
    "line_spurious_rate": (
        False,
        _spurious,
        MetricUnit.LINE,
        "Part des lignes de la sortie qu'aucune ligne de la vérité terrain ne "
        "touche : bruit, ornement, illustration lue comme une ligne.",
    ),
    "line_cross_region_rate": (
        False,
        _cross,
        MetricUnit.LINE,
        "Part des lignes de la sortie (appariables) candidates de lignes de "
        "plusieurs régions de la vérité terrain : colonnes ou blocs traversés.",
    ),
    "line_outside_reference_rate": (
        False,
        _outside,
        MetricUnit.LINE,
        "Part des lignes de la sortie hors de tout bloc de la vérité terrain, que "
        "les autres métriques de lignes ne jugent pas.",
    ),
}


def _relation(name: str) -> DocumentMetric:
    by_reference, count_page, unit, description = _RELATIONS[name]

    @document_metric(
        name=name,
        structure=True,
        segmentation=True,
        finalize=st.proportion,
        terms=st.proportion_terms if by_reference else None,
        macro=by_reference,
        input_types=_LAYOUTS,
        category=MetricCategory.EXPLORATORY,
        unit=unit,
        description=description,
        higher_is_better=False,
        tags=_TAGS,
    )
    def relation(ctx: DocContext) -> Proportion | None:
        if (pages := _pages(ctx)) is None:
            return None
        counts = [count_page(page) for page in pages]
        return Proportion(
            count=sum(c for c, _ in counts), total=sum(t for _, t in counts)
        )

    return relation


line_split_rate = _relation("line_split_rate")
line_merge_rate = _relation("line_merge_rate")
line_missed_char_rate = _relation("line_missed_char_rate")
line_spurious_rate = _relation("line_spurious_rate")
line_cross_region_rate = _relation("line_cross_region_rate")
line_outside_reference_rate = _relation("line_outside_reference_rate")

LINE_METRICS: tuple[DocumentMetric, ...] = (
    line_detection,
    line_split_rate,
    line_merge_rate,
    line_missed_char_rate,
    line_spurious_rate,
    line_cross_region_rate,
    line_outside_reference_rate,
)


__all__ = [
    "LINE_METRICS",
    "line_cross_region_rate",
    "line_detection",
    "line_merge_rate",
    "line_missed_char_rate",
    "line_outside_reference_rate",
    "line_split_rate",
    "line_spurious_rate",
]
