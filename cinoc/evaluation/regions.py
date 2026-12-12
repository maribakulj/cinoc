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

**Séparateurs** (D-401). Un filet — ``SeparatorRegion`` d'un PAGE,
``GraphicalElement`` d'un ALTO (dont c'est la définition : « un graphique qui
sépare des blocs ») — n'est pas une zone à trouver : aucun segmenteur n'en rend
comme des zones, et la presse en compte une sur cinq. Il n'est une unité
d'appariement d'aucun côté (:data:`SEPARATOR_TYPES`).

**Fusions et découpages admissibles** (D-402). Réunir deux paragraphes qui se
suivent dans une même colonne ne change rien à la lecture : le texte sort dans
le bon ordre. Réunir deux colonnes, ou deux articles, la brouille. Le cadre
d'évaluation de PRImA (Clausner *et al.*, ICDAR 2011), celui qui a servi à juger
les vérités terrain de presse d'Europeana Newspapers, distingue pour cette raison
les fusions et découpages « admissibles » des autres. Ils sont comptés à part
(:func:`relation_counts`) : un écart de grain n'est pas une erreur de lecture.

**Repères incohérents** (QC segmentation, Q1, D-317). Le repère commun met chaque
page à l'échelle de l'autre, axe par axe : une autre résolution ou une autre unité
(pixels, mm10) y est neutre. Des proportions qui diffèrent de plus de
:data:`FRAME_ASPECT_TOLERANCE` (recadrage, page tronquée) laissent soupçonner deux
surfaces différentes : la page reste mesurée — le repère par axe est un contrat (M8) —,
mais :func:`localization` le **signale** (``frame_mismatch``) et la valeur porte ce
qualificatif. Exclure une telle page relève du contrôle du corpus, avant la mesure.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from cinoc.domain.layout import CanonicalLayout, LayoutPage, OrderGroup, Region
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

#: Écart relatif toléré entre les rapports d'aspect de deux pages appariées : de quoi
#: absorber l'arrondi d'une réduction (IIIF, ``4947 × 6902`` contre ``2474 × 3451``),
#: pas un recadrage — une marge de 1 % sur un in-octavo, c'est déjà une ligne.
FRAME_ASPECT_TOLERANCE = 0.01

#: Types déclarés (en minuscules) d'un séparateur : hors de toute unité
#: d'appariement (voir le module).
SEPARATOR_TYPES = frozenset({"separatorregion", "separator", "graphical"})


def is_separator(declared: str | None) -> bool:
    """La région de type ``declared`` est-elle un séparateur (voir le module) ?"""
    return declared is not None and declared.strip().lower() in SEPARATOR_TYPES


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
    #: Au moins une page appariée aux proportions incohérentes (voir le module).
    frame_mismatch: bool = False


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


def frames_agree(ref_size: tuple[int, int], hyp_size: tuple[int, int]) -> bool:
    """Les deux pages ont-elles les mêmes proportions, à :data:`FRAME_ASPECT_TOLERANCE`
    près ? (Rapport des rapports d'aspect, en entiers jusqu'à la division.)"""
    (rw, rh), (hw, hh) = ref_size, hyp_size
    return abs((rw * hh) / (rh * hw) - 1) <= FRAME_ASPECT_TOLERANCE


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


def frame_factors(
    ref_page: LayoutPage | None, hyp_page: LayoutPage | None
) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
    """Les facteurs du repère commun de deux pages appariées (``None`` : page sans
    repère) — celui des régions, réutilisé par les lignes (``line_matching``)."""
    return _frames(_size(ref_page), _size(hyp_page))


def _units(page: LayoutPage | None, factors: tuple[int, int] | None) -> list[_Unit]:
    """Les unités d'une page, dans l'ordre déclaré, avec leur boîte (``None`` : non
    localisée) et leur rang dans la linéarisation de lecture de la page."""
    if page is None:
        return []
    sequence, _ = reading_sequence(page)
    rank = {id(region): k for k, region in enumerate(sequence)}
    units = []
    for region in (unit for top in page.regions for unit in region_units(top)):
        if is_separator(region.region_type):
            continue
        box = None
        if factors is not None:
            box = scale(geometry_box(region.geometry), *factors)
            if box is not None and (box[2] <= box[0] or box[3] <= box[1]):
                box = None  # largeur ou hauteur non positive : aire nulle
        units.append(_Unit(region, box, rank[id(region)]))
    return units


def localized_regions(page: LayoutPage) -> tuple[Region, ...]:
    """Les unités **localisées** d'une page seule, dans l'ordre déclaré : celles que
    :func:`match_pages` apparierait (feuilles, sans séparateur ni aire nulle). Vide
    pour une page sans dimensions."""
    factors = (1, 1) if _size(page) is not None else None
    return tuple(u.region for u in _units(page, factors) if u.box is not None)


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


@dataclass(frozen=True)
class _PagePair:
    ref_page: LayoutPage | None
    hyp_page: LayoutPage | None
    refs: list[_Unit]
    hyps: list[_Unit]
    #: Proportions incohérentes (signalées, voir le module).
    mismatch: bool


def _pages(reference: CanonicalLayout, hypothesis: CanonicalLayout) -> list[_PagePair]:
    out = []
    for rank in range(max(len(reference.pages), len(hypothesis.pages))):
        ref_page = reference.pages[rank] if rank < len(reference.pages) else None
        hyp_page = hypothesis.pages[rank] if rank < len(hypothesis.pages) else None
        ref_size, hyp_size = _size(ref_page), _size(hyp_page)
        mismatch = (
            ref_size is not None
            and hyp_size is not None
            and not frames_agree(ref_size, hyp_size)
        )
        ref_f, hyp_f = _frames(ref_size, hyp_size)
        out.append(
            _PagePair(
                ref_page,
                hyp_page,
                _units(ref_page, ref_f),
                _units(hyp_page, hyp_f),
                mismatch,
            )
        )
    return out


def localization(
    reference: CanonicalLayout, hypothesis: CanonicalLayout
) -> Localization:
    """Voir le module : ce qui est écarté, et si la référence est mesurable."""
    ref_lost = hyp_lost = mismatch = False
    total = located = 0
    for pair in _pages(reference, hypothesis):
        total += len(pair.refs)
        mismatch |= pair.mismatch
        ref_lost |= any(u.box is None for u in pair.refs)
        hyp_lost |= any(u.box is None for u in pair.hyps)
        located += sum(u.box is not None for u in pair.refs)
    return Localization(
        ref_lost,
        hyp_lost,
        measurable=total == 0 or located > 0,
        frame_mismatch=mismatch,
    )


def localization_qualifiers(
    reference: CanonicalLayout, hypothesis: CanonicalLayout
) -> tuple[Qualifier, ...]:
    """Les étiquettes que la localisation pose sur le ``MetricScore`` d'un document
    de structure (triées)."""
    lost = localization(reference, hypothesis)
    found: list[Qualifier] = []
    if lost.frame_mismatch:
        found.append("frame_mismatch")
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
    for pair in _pages(reference, hypothesis):
        ref_page, hyp_page = pair.ref_page, pair.hyp_page
        refs = [u for u in pair.refs if u.box is not None]
        hyps = [u for u in pair.hyps if u.box is not None]
        if pair.refs and not refs:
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


@dataclass(frozen=True)
class Relations:
    """Les relations hors bijection d'**une** page (définitions : § 2.4 d), par
    indice dans ``refs`` / ``hyps`` : ce que :func:`relation_counts` compte, et ce
    que le rapport colore région par région — une seule définition pour les deux.

    ``crossing`` : régions de référence dont la moitié au moins de l'une est dans
    l'autre (``2·|∩| ≥`` l'aire de la plus petite, D-401), exclues des deux
    relations suivantes — c'est le plus faible chevauchement qui pourrait, à lui
    seul, faire passer une segmentation identique à la vérité terrain pour une
    fusion ou un découpage ; en deçà (deux zones voisines qui se touchent de
    quelques pixels), les relations restent jugées ; ``merged`` : régions de
    référence saines dont au moins une autre partage une même région de la
    sortie qui les couvre chacune pour moitié au moins ; ``split`` : régions de
    référence saines qui contiennent pour moitié au moins chacune de deux
    régions de la sortie ou plus ; ``merging`` : ces régions de la sortie qui
    fusionnent ; ``fragments`` : celles qui découpent ; ``healthy`` : le nombre
    de régions de référence saines.

    Les quatre ensembles ``allowable_*`` en sont les parties **admissibles**
    (D-402) : une fusion l'est quand les régions qu'elle réunit se suivent
    directement dans un même groupe ordonné de l'ordre de lecture de la référence
    et sont **empilées** deux à deux (:func:`stacked`) ; un découpage, quand ses
    fragments sont empilés deux à deux — une coupe horizontale, qui ne tranche
    aucune ligne. Une région réunie par une fusion admissible et par une autre
    qui ne l'est pas n'est pas admissible."""

    crossing: frozenset[int]
    merged: frozenset[int]
    split: frozenset[int]
    merging: frozenset[int]
    fragments: frozenset[int]
    healthy: int
    allowable_merged: frozenset[int] = frozenset()
    allowable_split: frozenset[int] = frozenset()
    allowable_merging: frozenset[int] = frozenset()
    allowable_fragments: frozenset[int] = frozenset()


def stacked(a: Box, b: Box) -> bool:
    """Deux boîtes **empilées** : leurs étendues horizontales se recouvrent sur la
    moitié au moins de la plus étroite (``2·recouvrement ≥ min(largeurs)``, en
    entiers) — l'une au-dessus de l'autre, dans la même colonne, et non côte à
    côte."""
    overlap = min(a[2], b[2]) - max(a[0], b[0])
    return 2 * max(0, overlap) >= min(a[2] - a[0], b[2] - b[0])


def successions(
    page: LayoutPage | None, refs: Sequence[Region]
) -> frozenset[tuple[int, int]]:
    """Les paires ``(i, k)`` d'indices de ``refs`` telles que ``refs[k]`` suit
    **immédiatement** ``refs[i]`` dans un même groupe **ordonné** de l'ordre de
    lecture de ``page`` (la suite racine l'est) : les feuilles d'un identifiant
    nommé, dans l'ordre déclaré, puis celles du suivant. Un groupe imbriqué (un
    autre article) rompt la suite ; un groupe non ordonné, une région que l'ordre
    ne nomme pas n'en forment aucune. Ce qui n'est pas une unité de la page
    (séparateur, région non localisée) est sauté."""
    if page is None:
        return frozenset()
    index = {id(region): i for i, region in enumerate(refs)}
    by_id: dict[str, Region] = {}
    stack = list(page.regions)
    while stack:
        region = stack.pop()
        by_id.setdefault(region.id, region)
        stack.extend(region.regions)
    found: set[tuple[int, int]] = set()

    def walk(members: tuple[str | OrderGroup, ...], ordered: bool) -> None:
        slots: list[int | None] = []
        for member in members:
            if isinstance(member, OrderGroup):
                walk(member.members, member.ordered)
                slots.append(None)
                continue
            region = by_id.get(member)
            if region is not None:
                slots.extend(
                    index[id(u)] for u in region_units(region) if id(u) in index
                )
        if ordered:
            found.update(
                (a, b)
                for a, b in zip(slots, slots[1:], strict=False)
                if a is not None and b is not None
            )

    walk(page.reading_order, True)
    return frozenset(found)


def _chained(
    members: Sequence[int],
    after: frozenset[tuple[int, int]],
    boxes: Sequence[Box],
) -> bool:
    """``members`` se lisent d'un trait : chacun suit directement le précédent
    (``after``) et lui est empilé."""
    group = set(members)
    following = {a: b for a, b in after if a in group and b in group}
    starts = group - set(following.values())
    if len(starts) != 1:
        return False
    current = starts.pop()
    seen = 1
    while current in following:
        nxt = following[current]
        if not stacked(boxes[current], boxes[nxt]):
            return False
        current, seen = nxt, seen + 1
    return seen == len(group)


def page_relations(page: PageMatch) -> Relations:
    """Les :class:`Relations` de ``page``, sur ses régions localisées."""
    refs = list(enumerate(page.ref_boxes))
    hyps = list(enumerate(page.hyp_boxes))
    crossing = {
        i
        for i, a in refs
        if any(
            k != i and 2 * intersection(a, b) >= min(_aire(a), _aire(b))
            for k, b in refs
        )
    }
    healthy = [(i, b) for i, b in refs if i not in crossing]
    after = successions(page.ref_page, page.refs)
    merged: set[int] = set()
    merging: set[int] = set()
    merged_ok: set[int] = set()
    merged_bad: set[int] = set()
    merging_ok: set[int] = set()
    for j, d in hyps:
        under = [i for i, g in healthy if 2 * intersection(g, d) >= _aire(g)]
        if len(under) >= 2:
            merged.update(under)
            merging.add(j)
            if _chained(under, after, page.ref_boxes):
                merged_ok.update(under)
                merging_ok.add(j)
            else:
                merged_bad.update(under)
    split: set[int] = set()
    fragments: set[int] = set()
    split_ok: set[int] = set()
    fragments_ok: set[int] = set()
    for i, g in healthy:
        inside = [j for j, d in hyps if 2 * intersection(g, d) >= _aire(d)]
        if len(inside) >= 2:
            split.add(i)
            fragments.update(inside)
            boxes = [page.hyp_boxes[j] for j in inside]
            if all(stacked(a, b) for k, a in enumerate(boxes) for b in boxes[k + 1 :]):
                split_ok.add(i)
                fragments_ok.update(inside)
    return Relations(
        frozenset(crossing),
        frozenset(merged),
        frozenset(split),
        frozenset(merging),
        frozenset(fragments),
        len(healthy),
        frozenset(merged_ok - merged_bad),
        frozenset(split_ok),
        frozenset(merging_ok),
        frozenset(fragments_ok),
    )


def relation_counts(pages: Sequence[PageMatch]) -> dict[str, tuple[int, int]]:
    """``(k, n)`` de ``region_ref_overlap``, des fusions et des découpages, page par
    page (définitions : § 2.4 d), sur les régions localisées : ceux qui brouillent
    la lecture (``region_merge_rate``, ``region_split_rate``) et, à part, les
    admissibles (``region_merge_allowable_rate``, ``region_split_allowable_rate``,
    D-402)."""
    overlap = overlap_n = healthy_n = 0
    merged = split = merged_ok = split_ok = 0
    for page in pages:
        relations = page_relations(page)
        overlap += len(relations.crossing)
        overlap_n += len(page.ref_boxes)
        healthy_n += relations.healthy
        merged_ok += len(relations.allowable_merged)
        split_ok += len(relations.allowable_split)
        merged += len(relations.merged - relations.allowable_merged)
        split += len(relations.split - relations.allowable_split)
    return {
        "region_ref_overlap": (overlap, overlap_n),
        "region_merge_rate": (merged, healthy_n),
        "region_split_rate": (split, healthy_n),
        "region_merge_allowable_rate": (merged_ok, healthy_n),
        "region_split_allowable_rate": (split_ok, healthy_n),
    }


def _aire(box: Box) -> int:
    return (box[2] - box[0]) * (box[3] - box[1])


__all__ = [
    "SEPARATOR_TYPES",
    "Localization",
    "PageMatch",
    "Relations",
    "frame_factors",
    "frames_agree",
    "is_separator",
    "localization",
    "localized_regions",
    "localization_qualifiers",
    "match_pages",
    "page_relations",
    "region_text",
    "relation_counts",
    "stacked",
    "successions",
]
