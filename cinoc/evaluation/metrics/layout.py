"""Métriques de structure par bloc (couche 3) — détection, texte par région, ordre
de lecture, identité de ligne, relations hors bijection.

**Un seul appariement** (``evaluation.matching``, via ``evaluation.regions``) sert
toutes les métriques de régions : optimum lexicographique, admissibilité exacte
``2·|∩| ≥ |∪|``, page par page, régions **feuilles**, sans le moindre identifiant
— sauf sous **filiation vérifiée** (``DocContext.inherited``), où les régions qui
portent le même id **et** la même géométrie que celles de la vérité terrain sont
appariées d'avance (§ 2.4 a). Deux systèmes ne partagent jamais leurs ids par
nécessité, et des ids partagés par hasard ne prouvent aucune homologie.

- ``region_detection`` : F1 des régions appariées. Sous filiation, le runner la
  déclare non applicable (``regions_inherited``) : l'hypothèse a hérité ses régions
  de la vérité terrain, la mesurer contre elle ne mesure aucune segmentation.
- ``region_cer`` : texte **par région** — éditions des paires, texte d'hypothèse
  non apparié, texte de référence non apparié (M4) : perdre une région n'est
  jamais mieux noté qu'une coquille.
- ``reading_order_tau`` : paires que la **référence ordonne** (à travers un groupe
  ordonné) que l'hypothèse inverse, sur les régions appariées (M5) ;
  ``reading_order_coverage`` en est le compagnon.
- ``line_identity_*`` : lignes appariées par identifiant, **seulement sous
  filiation** ; une ligne de même id mais de géométrie différente est perdue et
  la ligne d'hypothèse insérée (P19, O1).
- ``region_ref_overlap``, ``region_merge_rate``, ``region_split_rate`` : fusions et
  scissions, **hors bijection** (§ 2.4 c) : elles ne modifient ni tp, ni fp, ni fn ;
  les fusions et scissions **admissibles** — paragraphes qui se suivent, coupe
  horizontale — sont comptées à part (``region_merge_allowable_rate``,
  ``region_split_allowable_rate``, D-337) : un écart de grain, pas une erreur.

Chaque métrique rend sa **statistique** (``evaluation.statistics``). Convention
métier (CLAUDE.md §3) : **niveau absent → non applicable (``None``)**.
"""

from __future__ import annotations

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.evaluation import MetricCategory, MetricUnit
from cinoc.domain.layout import CanonicalLayout, Line
from cinoc.evaluation import statistics as st
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.metric import DocumentMetric, document_metric
from cinoc.evaluation.metrics.text import _edit_distance
from cinoc.evaluation.regions import (
    PageMatch,
    localization,
    match_pages,
    region_text,
    relation_counts,
)
from cinoc.evaluation.statistics import ErrorCounts, MatchCounts, Proportion
from cinoc.formats.layout_text import ordered_pairs, reading_sequence, region_units

_LAYOUTS = (ArtifactType.LAYOUT, ArtifactType.LAYOUT)


def _layout_pair(ctx: DocContext) -> tuple[CanonicalLayout, CanonicalLayout]:
    if not isinstance(ctx.reference, CanonicalLayout) or not isinstance(
        ctx.hypothesis, CanonicalLayout
    ):
        raise EvaluationError(
            "métrique structure : reference et hypothesis doivent être des "
            "CanonicalLayout."
        )
    return ctx.reference, ctx.hypothesis


def _pages(ctx: DocContext) -> list[PageMatch]:
    reference, hypothesis = _layout_pair(ctx)
    return match_pages(reference, hypothesis, inherited=ctx.inherited)


def _measurable(ctx: DocContext) -> bool:
    """La référence a de quoi être mesurée : aucune unité, ou une localisée au moins
    (sinon, niveau absent : « non applicable »)."""
    reference, hypothesis = _layout_pair(ctx)
    return localization(reference, hypothesis).measurable


@document_metric(
    name="region_cer",
    structure=True,
    finalize=st.error_ratio,
    terms=st.error_terms,
    input_types=_LAYOUTS,
    category=MetricCategory.ADAPTED,
    unit=MetricUnit.CHARACTER,
    description=(
        "CER par région sur le CanonicalLayout : éditions des régions appariées, "
        "texte d'hypothèse non apparié et texte de référence non apparié."
    ),
    higher_is_better=False,
    tags=frozenset({"structure", "edit_distance", "layout"}),
)
def region_cer(ctx: DocContext) -> ErrorCounts | None:
    """Le niveau texte d'une sortie est un fait **déclaré** (``layout_text_level``,
    posé par l'exécution comme la filiation) : un segmenteur n'a pas de texte, la
    métrique ne lui est pas applicable ; toute autre sortie en a un, et une page
    vide ou sans ligne perd tout ce que la référence portait. Côté vérité terrain,
    le niveau texte se lit dans son contenu : aucune région **localisée** ne porte
    de ligne → non applicable."""
    if ctx.layout_text_level == "absent":
        return None
    pages = _pages(ctx)
    if not any(region.lines for page in pages for region in page.refs):
        return None
    errors = length = 0
    for page in pages:
        ref_texts = [region_text(r) or "" for r in page.refs]
        hyp_texts = [region_text(h) or "" for h in page.hyps]
        paired = dict(page.pairs)
        errors += sum(
            _edit_distance(ref_texts[i], hyp_texts[j]) for i, j in paired.items()
        )
        errors += sum(len(t) for i, t in enumerate(ref_texts) if i not in paired)
        matched_hyps = page.matched_hyps
        errors += sum(len(t) for j, t in enumerate(hyp_texts) if j not in matched_hyps)
        length += sum(len(t) for t in ref_texts)
    return ErrorCounts(errors=errors, reference_length=length)


@document_metric(
    name="region_detection",
    structure=True,
    segmentation=True,
    finalize=st.f1,
    input_types=_LAYOUTS,
    category=MetricCategory.ADAPTED,
    unit=MetricUnit.REGION,
    description=(
        "F1 des régions feuilles appariées (optimum, IoU ≥ 1/2 exact), page par "
        "page."
    ),
    higher_is_better=True,
    tags=frozenset({"structure", "layout", "geometry", "detection", "segmentation"}),
)
def region_detection(ctx: DocContext) -> MatchCounts | None:
    if not _measurable(ctx):
        return None
    pages = _pages(ctx)
    tp = sum(len(page.pairs) for page in pages)
    return MatchCounts(
        tp=tp,
        fp=sum(len(page.hyps) for page in pages) - tp,
        fn=sum(len(page.refs) for page in pages) - tp,
    )


def _relation(name: str) -> DocumentMetric:
    @document_metric(
        name=name,
        segmentation=True,
        structure=True,
        finalize=st.proportion,
        terms=st.proportion_terms,
        input_types=_LAYOUTS,
        category=MetricCategory.EXPLORATORY,
        unit=MetricUnit.REGION,
        description={
            "region_ref_overlap": (
                "Part des régions de la vérité terrain dont la moitié au moins de "
                "l'une est dans une autre (2·|∩| ≥ la plus petite) : leurs fusions "
                "et scissions ne se mesurent pas."
            ),
            "region_merge_rate": (
                "Part des régions de la vérité terrain (sans recouvrement) "
                "couvertes par une région d'hypothèse qui en couvre au moins "
                "deux (IoGT ≥ 1/2), hors fusions admissibles : fusions qui "
                "brouillent la lecture."
            ),
            "region_split_rate": (
                "Part des régions de la vérité terrain (sans recouvrement) "
                "couvertes par au moins deux régions d'hypothèse (IoDT ≥ 1/2), "
                "hors coupes horizontales : scissions qui tranchent les lignes."
            ),
            "region_merge_allowable_rate": (
                "Part des régions de la vérité terrain (sans recouvrement) "
                "fusionnées avec celles qui les suivent dans un même groupe "
                "ordonné, empilées dans la même colonne : un écart de grain."
            ),
            "region_split_allowable_rate": (
                "Part des régions de la vérité terrain (sans recouvrement) "
                "scindées en morceaux empilés (coupe horizontale) : un écart de "
                "grain."
            ),
        }[name],
        higher_is_better=False,
        tags=frozenset({"structure", "layout", "geometry", "segmentation"}),
    )
    def relation(ctx: DocContext) -> Proportion | None:
        if not _measurable(ctx):
            return None
        count, total = relation_counts(_pages(ctx))[name]
        return Proportion(count=count, total=total)

    return relation


region_ref_overlap = _relation("region_ref_overlap")
region_merge_rate = _relation("region_merge_rate")
region_split_rate = _relation("region_split_rate")
region_merge_allowable_rate = _relation("region_merge_allowable_rate")
region_split_allowable_rate = _relation("region_split_allowable_rate")


def _lines(layout: CanonicalLayout) -> dict[tuple[int, str], Line]:
    """``{(rang de page, id de ligne): ligne}``. Les lignes sans identifiant sont
    **ignorées** : sans identité, elles n'ont rien à quoi être appariées."""
    return {
        (rank, line.id): line
        for rank, page in enumerate(layout.pages)
        for top in page.regions
        for region in region_units(top)
        for line in region.lines
        if line.id
    }


def _homologous(ref: Line, hyp: Line | None) -> bool:
    """Deux lignes de même id sont homologues si leurs géométries sont
    **identiques** (boîte et polygone, en entiers) : sinon c'est une autre ligne
    sous le même nom (P19)."""
    return hyp is not None and ref.geometry == hyp.geometry


@document_metric(
    name="line_identity_cer",
    finalize=st.error_ratio,
    terms=st.error_terms,
    input_types=_LAYOUTS,
    category=MetricCategory.ADAPTED,
    unit=MetricUnit.CHARACTER,
    description=(
        "CER par ligne appariée par IDENTITÉ, sous filiation vérifiée : une ligne "
        "perdue compte toute sa longueur, une ligne ajoutée ses insertions."
    ),
    higher_is_better=False,
    tags=frozenset({"structure", "edit_distance", "layout", "identity"}),
)
def line_identity_cer(ctx: DocContext) -> ErrorCounts | None:
    """CER par ligne, lignes appariées par leur **identifiant** — seulement sous
    filiation vérifiée (P19) : sans elle, des lignes de même id ne prouvent
    aucune homologie (« non applicable »).

    Le banc apparie sinon les lignes par un alignement de Levenshtein sur des
    *listes de lignes* — une devinette. Quand la chaîne a **hérité** les lignes de
    la vérité terrain, l'appariement est **connu** (mesuré sur
    ``corpus/37-GT-BNL``, 522 lignes : la devinette diverge sur 57 lignes et
    porte le CER moyen par ligne de 0,1188 à 0,1879). Une ligne de référence sans
    homologue est **perdue** (toute sa longueur au numérateur) ; une ligne
    d'hypothèse sans homologue, **insérée** (O1 : les lignes fantômes comptent
    leurs insertions).
    """
    if not ctx.inherited or ctx.layout_text_level == "absent":
        return None
    reference, hypothesis = _layout_pair(ctx)
    ref_lines, hyp_lines = _lines(reference), _lines(hypothesis)
    if not ref_lines:
        return None  # la VT n'a aucune ligne : pas de niveau texte à lire
    errors = length = 0
    for key, ref in ref_lines.items():
        hyp = hyp_lines.get(key)
        errors += (
            _edit_distance(ref.text, hyp.text)  # type: ignore[union-attr]
            if _homologous(ref, hyp)
            else len(ref.text)
        )
        length += len(ref.text)
    errors += sum(
        len(hyp.text)
        for key, hyp in hyp_lines.items()
        if not (key in ref_lines and _homologous(ref_lines[key], hyp))
    )
    return ErrorCounts(errors=errors, reference_length=length)


@document_metric(
    name="line_identity_coverage",
    finalize=st.proportion,
    terms=st.proportion_terms,
    input_types=_LAYOUTS,
    category=MetricCategory.EXPLORATORY,
    unit=MetricUnit.LINE,
    description="Part des lignes de référence retrouvées, sous filiation vérifiée.",
    higher_is_better=True,
    tags=frozenset({"structure", "layout", "identity", "coverage"}),
)
def line_identity_coverage(ctx: DocContext) -> Proportion | None:
    """Part des lignes de référence que l'hypothèse porte **sous le même id et la
    même géométrie**, sous filiation vérifiée. Une étape qui perd des lignes, en
    fusionne, ou leur réattribue un identifiant fait chuter ce chiffre — et c'est
    invisible dans un CER, qui n'a aucun moyen de signaler qu'une ligne a disparu
    plutôt que d'être mal transcrite."""
    if not ctx.inherited or ctx.layout_text_level == "absent":
        return None
    reference, hypothesis = _layout_pair(ctx)
    ref_lines, hyp_lines = _lines(reference), _lines(hypothesis)
    if not ref_lines:
        return None
    found = sum(
        1 for key, ref in ref_lines.items() if _homologous(ref, hyp_lines.get(key))
    )
    return Proportion(count=found, total=len(ref_lines))


def _order(ctx: DocContext) -> tuple[int, int, int]:
    """``(discordantes, paires que la référence ordonne, régions appariées)``,
    page par page, sur les régions appariées."""
    discordant = total = matched = 0
    for page in _pages(ctx):
        matched += len(page.pairs)
        if page.ref_page is None or page.hyp_page is None:
            continue
        ref_sequence, _ = reading_sequence(page.ref_page)
        hyp_sequence, _ = reading_sequence(page.hyp_page)
        ref_index = {id(region): k for k, region in enumerate(page.refs)}
        hyp_rank = {id(region): k for k, region in enumerate(hyp_sequence)}
        partner = {
            ref_index_: id(page.hyps[j]) for ref_index_, j in page.pairs
        }
        for a, b in ordered_pairs(page.ref_page, ref_sequence):
            # ``sequence`` porte aussi le texte propre d'un bloc composé : seules
            # les régions feuilles s'apparient.
            left, right = (
                partner.get(ref_index.get(id(ref_sequence[a]), -1)),
                partner.get(ref_index.get(id(ref_sequence[b]), -1)),
            )
            if left is None or right is None:
                continue
            total += 1
            discordant += hyp_rank[left] > hyp_rank[right]
    return discordant, total, matched


@document_metric(
    name="reading_order_tau",
    structure=True,
    macro=False,
    finalize=st.proportion,
    input_types=_LAYOUTS,
    category=MetricCategory.ADAPTED,
    unit=MetricUnit.REGION,
    description=(
        "Désaccord d'ordre de lecture (Kendall normalisé) : part des paires de "
        "blocs que la référence ordonne et que l'hypothèse range à l'envers."
    ),
    higher_is_better=False,
    tags=frozenset({"structure", "layout", "reading_order"}),
)
def reading_order_tau(ctx: DocContext) -> Proportion | None:
    """Attribue à l'**ordonnancement** ce que le CER attribuerait à la lecture.

    Un texte projeté dans le mauvais ordre a un CER catastrophique, mais ce CER
    ne dit pas où est la faute. Celle-ci ne mesure que l'ordre — et seulement sur
    les régions appariées, la détection ayant sa propre métrique, et sur les
    paires que la référence **ordonne** : un groupe non ordonné n'impose rien. La
    position d'une région d'hypothèse est lue dans la linéarisation canonique de
    **l'hypothèse** (groupes non ordonnés rangés géométriquement).
    """
    if not _measurable(ctx):
        return None
    discordant, total, _ = _order(ctx)
    return Proportion(count=discordant, total=total)


@document_metric(
    name="reading_order_coverage",
    structure=True,
    finalize=st.proportion,
    terms=st.proportion_terms,
    input_types=_LAYOUTS,
    category=MetricCategory.EXPLORATORY,
    unit=MetricUnit.REGION,
    description="Part des blocs de la référence que l'hypothèse a retrouvés.",
    higher_is_better=True,
    tags=frozenset({"structure", "layout", "reading_order"}),
)
def reading_order_coverage(ctx: DocContext) -> Proportion | None:
    """Le compagnon obligatoire du désaccord : un ordre parfait sur deux blocs
    trouvés sur trente n'est pas un bon résultat, et la distance seule le dirait
    excellent."""
    if not _measurable(ctx):
        return None
    _, _, matched = _order(ctx)
    return Proportion(
        count=matched, total=sum(len(page.refs) for page in _pages(ctx))
    )


LAYOUT_METRICS: tuple[DocumentMetric, ...] = (
    region_cer,
    region_detection,
    region_ref_overlap,
    region_merge_rate,
    region_split_rate,
    region_merge_allowable_rate,
    region_split_allowable_rate,
    line_identity_cer,
    line_identity_coverage,
    reading_order_tau,
    reading_order_coverage,
)


__all__ = [
    "LAYOUT_METRICS",
    "line_identity_cer",
    "line_identity_coverage",
    "reading_order_coverage",
    "reading_order_tau",
    "region_cer",
    "region_detection",
    "region_merge_allowable_rate",
    "region_merge_rate",
    "region_ref_overlap",
    "region_split_allowable_rate",
    "region_split_rate",
]
