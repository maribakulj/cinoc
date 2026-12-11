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
  **transcrit** de la VT (un tableau délimité sans son texte n'en est pas un,
  D-341), que les autres métriques ne jugent pas (Q3, D-320) — ce que la VT ne
  couvre pas, montré au lieu d'être compté en trop ou passé sous silence.
- ``baseline_deviation_rate`` : part des lignes appariées dont la ligne de base
  s'écarte de celle de la VT de plus d'un quart de la hauteur de ligne (D-325).
- ``line_misorder_rate`` : part des lignes appariées **hors de leur place** dans
  l'ordre de leur région de la VT — le plus petit nombre de lignes à déplacer pour
  le rétablir (D-325).
- ``reference_region_cer`` : le texte de la sortie rangé par région de la VT
  (D-327) ; ``reference_group_cer`` : le même, par groupe de régions qu'un même
  texte de la sortie recouvre (D-338).

Convention métier (CLAUDE.md §3) : **niveau absent → non applicable (``None``)** —
aucune ligne localisée dans la VT.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.evaluation import MetricCategory, MetricUnit
from cinoc.domain.layout import CanonicalLayout
from cinoc.evaluation import statistics as st
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.line_matching import LinePageMatch, match_lines
from cinoc.evaluation.metric import DocumentMetric, document_metric
from cinoc.evaluation.region_attribution import region_costs
from cinoc.evaluation.statistics import ErrorCounts, MatchCounts, Proportion

_LAYOUTS = (ArtifactType.LAYOUT, ArtifactType.LAYOUT)
_TAGS = frozenset({"structure", "layout", "geometry", "segmentation", "lines"})


def _pages(
    ctx: DocContext, *, region_texts: bool = False
) -> list[LinePageMatch] | None:
    """L'appariement des lignes, ou ``None`` si la VT n'a aucune ligne localisée —
    ni, avec ``region_texts``, aucune région localisée à texte (D-335)."""
    if not isinstance(ctx.reference, CanonicalLayout) or not isinstance(
        ctx.hypothesis, CanonicalLayout
    ):
        raise EvaluationError(
            "métrique de lignes : reference et hypothesis doivent être des "
            "CanonicalLayout."
        )
    pages = match_lines(ctx.reference, ctx.hypothesis)
    if not any(
        page.ref_lines or (region_texts and page.ref_region_texts) for page in pages
    ):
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


def _paired(
    ctx: DocContext, count_page: Callable[[LinePageMatch], tuple[int, int]]
) -> Proportion | None:
    """Une proportion sur des lignes **appariées** ; ``None`` si rien n'est à
    comparer (aucune paire, ou un niveau — la ligne de base — absent)."""
    if (pages := _pages(ctx)) is None:
        return None
    counts = [count_page(page) for page in pages]
    total = sum(t for _, t in counts)
    if total == 0:
        return None
    return Proportion(count=sum(c for c, _ in counts), total=total)


def _baseline_off(page: LinePageMatch) -> tuple[int, int]:
    """Paires dont les deux lignes déclarent une ligne de base : celles qui
    s'écartent de plus d'un quart de la hauteur de la ligne de la VT."""
    off = total = 0
    for i, j in page.pairs:
        ref, hyp = page.ref_baselines[i], page.hyp_baselines[j]
        if ref is None or hyp is None:
            continue
        total += 1
        height = page.ref_boxes[i][3] - page.ref_boxes[i][1]
        off += 4 * abs(ref - hyp) > height
    return off, total


def _longest_increasing(values: list[int]) -> int:
    """Longueur de la plus longue sous-suite strictement croissante (patience)."""
    tails: list[int] = []
    for value in values:
        k = bisect_left(tails, value)
        tails[k : k + 1] = [value]
    return len(tails)


def _misordered(page: LinePageMatch) -> tuple[int, int]:
    """Lignes appariées, et celles à déplacer pour que la sortie (ordre de son
    fichier) suive l'ordre de chaque région de la VT : ``n`` moins la plus longue
    sous-suite déjà dans l'ordre."""
    by_region: dict[str, list[tuple[int, int]]] = {}
    for i, j in page.pairs:
        by_region.setdefault(page.ref_regions[i], []).append((i, j))
    moved = 0
    for pairs in by_region.values():
        order = [j for _, j in sorted(pairs)]
        moved += len(order) - _longest_increasing(order)
    return moved, len(page.pairs)


@document_metric(
    name="baseline_deviation_rate",
    structure=True,
    segmentation=True,
    finalize=st.proportion,
    macro=False,
    input_types=_LAYOUTS,
    category=MetricCategory.EXPLORATORY,
    unit=MetricUnit.LINE,
    description=(
        "Part des lignes appariées dont la ligne de base s'écarte de celle de la "
        "vérité terrain de plus d'un quart de la hauteur de ligne."
    ),
    higher_is_better=False,
    tags=_TAGS | {"baseline"},
)
def baseline_deviation_rate(ctx: DocContext) -> Proportion | None:
    return _paired(ctx, _baseline_off)


@document_metric(
    name="line_misorder_rate",
    structure=True,
    segmentation=True,
    finalize=st.proportion,
    macro=False,
    input_types=_LAYOUTS,
    category=MetricCategory.EXPLORATORY,
    unit=MetricUnit.LINE,
    description=(
        "Part des lignes appariées hors de leur place dans l'ordre de leur région "
        "de la vérité terrain : le moins de lignes à déplacer pour le rétablir."
    ),
    higher_is_better=False,
    tags=_TAGS | {"reading_order"},
)
def line_misorder_rate(ctx: DocContext) -> Proportion | None:
    return _paired(ctx, _misordered)


@document_metric(
    name="reference_region_cer",
    structure=True,
    finalize=st.error_ratio,
    terms=st.error_terms,
    input_types=_LAYOUTS,
    category=MetricCategory.ADAPTED,
    unit=MetricUnit.CHARACTER,
    description=(
        "CER par région de la vérité terrain : chaque ligne de la sortie rejoint "
        "la région qu'elle recouvre le plus (par la boîte de sa région si elle "
        "n'en a pas), son texte y est comparé à celui de la région. Le coût "
        "d'une segmentation, à reconnaisseur constant."
    ),
    higher_is_better=False,
    tags=frozenset({"structure", "layout", "edit_distance", "lines"}),
)
def reference_region_cer(ctx: DocContext) -> ErrorCounts | None:
    """Le texte de la sortie **regroupé par région de la VT** (QC segmentation Q8,
    D-327) : ni l'appariement des blocs (une colonne fusionnée garde son texte) ni
    l'ordre **entre** régions n'y entrent ; une ligne coupée, fusionnée ou mal
    placée y coûte ses éditions. Les lignes hors des blocs de la VT ne sont pas
    jugées (Q3) ; celles des blocs qui ne recouvrent aucune région comptent en
    insertions. Un segmenteur sans texte : non applicable. Une VT à régions seules
    se mesure par ses régions localisées, une sortie sans lignes localisées par
    les régions qui portent son texte (D-335)."""
    if ctx.layout_text_level == "absent":
        return None
    pages = _pages(ctx, region_texts=True)
    if pages is None:
        return None
    costs = [cost for page in pages for cost in region_costs(page)]
    return ErrorCounts(
        errors=sum(cost.errors for cost in costs),
        reference_length=sum(cost.chars for cost in costs),
    )


@document_metric(
    name="reference_group_cer",
    structure=True,
    finalize=st.error_ratio,
    terms=st.error_terms,
    input_types=_LAYOUTS,
    category=MetricCategory.ADAPTED,
    unit=MetricUnit.CHARACTER,
    description=(
        "CER par groupe de régions de la vérité terrain : celles qu'un même texte "
        "de la sortie recouvre (la moitié de leur aire au moins) sont comparées "
        "d'un seul tenant. Un bloc plus gros que les régions de la VT n'y coûte "
        "que ce qu'il lit mal."
    ),
    higher_is_better=False,
    tags=frozenset({"structure", "layout", "edit_distance", "lines"}),
)
def reference_group_cer(ctx: DocContext) -> ErrorCounts | None:
    """``reference_region_cer`` au grain que la sortie permet (D-338) : un lecteur
    de bloc sans géométrie de ligne range tout son bloc dans une seule région de la
    VT, et le CER par région lui compte la **granularité** de ses blocs (les
    paragraphes voisins paraissent vides) quand il lit juste. Le groupement la
    neutralise ; texte perdu, inventé ou mêlé entre groupes coûte comme avant."""
    if ctx.layout_text_level == "absent":
        return None
    pages = _pages(ctx, region_texts=True)
    if pages is None:
        return None
    costs = [cost for page in pages for cost in region_costs(page, grouped=True)]
    return ErrorCounts(
        errors=sum(cost.errors for cost in costs),
        reference_length=sum(cost.chars for cost in costs),
    )


LINE_METRICS: tuple[DocumentMetric, ...] = (
    line_detection,
    line_split_rate,
    line_merge_rate,
    line_missed_char_rate,
    line_spurious_rate,
    line_cross_region_rate,
    line_outside_reference_rate,
    baseline_deviation_rate,
    line_misorder_rate,
    reference_region_cer,
    reference_group_cer,
)


__all__ = [
    "LINE_METRICS",
    "baseline_deviation_rate",
    "line_cross_region_rate",
    "line_detection",
    "line_merge_rate",
    "line_missed_char_rate",
    "line_misorder_rate",
    "line_outside_reference_rate",
    "line_split_rate",
    "line_spurious_rate",
]
