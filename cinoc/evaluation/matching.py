"""L'appariement **unique** (K5, ``CONTRATS.md`` § 2.4 a) — couche 3.

Un seul appariement sert les boîtes de régions (détection, texte par région,
ordre de lecture, relations) et les empans d'entités nommées (P20, R8) : une
fonction, :func:`match`, des objets à boîte entière et, au plus, un texte et un
groupe de compatibilité (le label d'une entité).

**Admissibilité, exacte (P17, O2).** Une paire ``(référence i, hypothèse j)`` est
admissible quand ``|∩| > 0`` et ``2·|∩| ≥ |∪|`` — l'IoU ≥ 1/2, inclusive —, en
**entiers**, dans un repère commun : les coordonnées de chaque page sont
multipliées par ``ppcm(largeurs) / largeur`` (resp. des hauteurs), ce qui est
l'IoU des coordonnées relatives en ``Fraction``, sans une division. L'IoU
flottante (``x / largeur``) rendait tantôt 0,4999…, tantôt 0,5 pour la même paire :
la largeur de la page décidait du seuil. Une boîte sans géométrie, ou d'aire
nulle, n'est admissible à aucune paire.

**L'optimum** maximise, dans l'ordre lexicographique : (1) le nombre de paires
admissibles ; (2) Σ IoU ; (3) − Σ distance d'édition des textes appariés (un texte
absent vaut ``""``) ; (4) l'ordre canonique — clé = ``(y0, x0, y1, x1, texte, rang
de lecture)`` ; les paires admissibles, rangées par clé de la référence puis de
l'hypothèse, sont lexicographiquement les premières possibles (le vecteur
indicateur de l'appariement est maximal). **Aucun identifiant ni indice de
déclaration n'intervient** : les poids de départage se calculent sur les rangs
canoniques des clés, et le rang de lecture rend chaque clé unique d'un côté.

**Calcul exact, par composante connexe** du graphe d'admissibilité. Les critères
sont additifs, donc l'optimum d'une page est la réunion des optima de ses
composantes : chacune a un poids **entier** — chaque critère multiplié par une
borne strictement supérieure au maximum de tous les suivants — et l'affectation
hongroise se fait en entiers Python. L'IoU est ramenée au dénominateur commun des
seules unions des paires admissibles de la **composante** (un ppcm de toute la
page atteignait 63 334 bits à n = 100) ; ``linear_sum_assignment`` (flottants) est
l'oracle des tests, jamais le calcul.

**Admissibilité des lignes** (QC segmentation, Q4, D-319). L'appelant peut
remplacer la règle d'IoU par un autre prédicat exact sur deux boîtes du repère
commun (``admissible``) : celui des lignes (``line_matching``) ignore l'épaisseur
qu'une convention prête à une ligne. Le moteur, ses critères et son départage restent
**les mêmes** — un seul appariement (K5) ; seul change ce qui est candidat.

**Paires héritées** (étape 1, C4). Sous filiation vérifiée, les paires que
l'appelant a établies (``fixed``) sont **fixées avant** toute optimisation : elles
ne participent à aucun critère, et leurs objets ne s'apparient plus.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from math import lcm

from rapidfuzz.distance import Levenshtein

#: Boîte ``(x0, y0, x1, y1)`` en entiers, dans le repère de sa page.
Box = tuple[int, int, int, int]


@dataclass(frozen=True)
class Candidate:
    """Un objet à apparier : sa boîte (``None`` : aucune géométrie), son texte
    (``None`` : aucun, le critère 3 l'ignore) et son groupe de compatibilité
    (deux objets de groupes différents ne s'apparient jamais ; ``None`` : un
    seul groupe)."""

    box: Box | None
    text: str | None = None
    group: str | None = None
    #: Rang de l'objet dans la linéarisation de lecture (N7) de son côté : il rend la
    #: clé du critère 4 unique, donc l'appariement invariant par permutation des
    #: déclarations (§ 2.4 d). ``0`` quand l'objet n'a pas d'ordre (un empan).
    rank: int = 0


def _area(box: Box) -> int:
    return (box[2] - box[0]) * (box[3] - box[1])


def scale(box: Box | None, fx: int, fy: int) -> Box | None:
    """``box`` dans le repère commun (facteurs entiers par axe)."""
    if box is None:
        return None
    return box[0] * fx, box[1] * fy, box[2] * fx, box[3] * fy


def common_factors(
    ref_size: tuple[int, int], hyp_size: tuple[int, int]
) -> tuple[tuple[int, int], tuple[int, int]]:
    """Les facteurs ``((fx, fy) de la référence, (fx, fy) de l'hypothèse)`` du
    repère commun de deux pages de dimensions entières (égales : 1, 1)."""
    lx, ly = lcm(ref_size[0], hyp_size[0]), lcm(ref_size[1], hyp_size[1])
    return (
        (lx // ref_size[0], ly // ref_size[1]),
        (lx // hyp_size[0], ly // hyp_size[1]),
    )


def intersection(a: Box, b: Box) -> int:
    """Aire de ``a ∩ b`` (0 si les boîtes ne se recouvrent pas), en entiers."""
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    return width * height if width > 0 and height > 0 else 0


def is_admissible(a: Box, b: Box) -> bool:
    """``|∩| > 0`` et ``2·|∩| ≥ |∪|`` (O2), exact."""
    inter = intersection(a, b)
    return inter > 0 and 2 * inter >= _area(a) + _area(b) - inter


@dataclass(frozen=True)
class _Edge:
    ref: int
    hyp: int
    inter: int
    union: int
    distance: int


def _edges(
    refs: Sequence[Candidate], hyps: Sequence[Candidate], skip_ref: set[int],
    skip_hyp: set[int], admissible: Callable[[Box, Box], bool] | None = None,
) -> list[_Edge]:
    edges: list[_Edge] = []
    for i, r in enumerate(refs):
        if i in skip_ref or r.box is None or _area(r.box) <= 0:
            continue
        for j, h in enumerate(hyps):
            if j in skip_hyp or h.box is None or _area(h.box) <= 0:
                continue
            if r.group != h.group:
                continue
            inter = intersection(r.box, h.box)
            union = _area(r.box) + _area(h.box) - inter
            if inter > 0 and (
                admissible(r.box, h.box) if admissible else 2 * inter >= union
            ):
                # Un texte absent vaut ``""`` (§ 2.4 d) : il n'a pas « distance 0 »
                # avec tous les textes.
                distance = int(Levenshtein.distance(r.text or "", h.text or ""))
                edges.append(_Edge(i, j, inter, union, distance))
    return edges


def _components(edges: list[_Edge]) -> list[list[_Edge]]:
    """Composantes connexes du graphe biparti des arêtes admissibles."""
    parent: dict[tuple[str, int], tuple[str, int]] = {}

    def find(node: tuple[str, int]) -> tuple[str, int]:
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for e in edges:
        a, b = find(("r", e.ref)), find(("h", e.hyp))
        if a != b:
            parent[b] = a
    groups: dict[tuple[str, int], list[_Edge]] = {}
    for e in edges:
        groups.setdefault(find(("r", e.ref)), []).append(e)
    return list(groups.values())


def _dense_ranks(keys: Sequence[tuple[int | str, ...]]) -> list[int]:
    order = {key: rank for rank, key in enumerate(sorted(set(keys)))}
    return [order[key] for key in keys]


def _canonical_key(item: Candidate) -> tuple[int | str, ...]:
    """clé(r) = (y0, x0, y1, x1, texte, rang de lecture) : le critère 4 (§ 2.4 d).
    Les rangs denses de ces clés — jamais l'indice de déclaration — départagent."""
    box = item.box
    if box is None:
        return ()
    return (box[1], box[0], box[3], box[2], item.text or "", item.rank)


def _weights(
    edges: list[_Edge], ref_keys: list[int], hyp_keys: list[int]
) -> dict[tuple[int, int], int]:
    """Le poids **entier** de chaque arête d'une composante (voir le module)."""
    common = lcm(*{e.union for e in edges})
    iou = {(e.ref, e.hyp): e.inter * (common // e.union) for e in edges}
    farthest = max(e.distance for e in edges)
    # Critère 4 : le vecteur indicateur des paires, rangées par (clé de la référence,
    # clé de l'hypothèse), est lexicographiquement maximal. Les références, dans
    # l'ordre canonique, sont les « chiffres » d'un nombre en base ``B`` ; le chiffre
    # d'une référence est d'autant plus grand que le rang canonique de son
    # hypothèse est petit (0 : non appariée). Comparer ces nombres est comparer les
    # vecteurs indicateurs — avec ``len(refs)`` chiffres, non une puissance de deux
    # par arête.
    refs = sorted({e.ref for e in edges}, key=lambda i: (ref_keys[i], i))
    hyps = sorted({e.hyp for e in edges}, key=lambda j: (hyp_keys[j], j))
    place = {i: len(refs) - 1 - k for k, i in enumerate(refs)}
    digit = {j: len(hyps) - k for k, j in enumerate(hyps)}
    base = len(hyps) + 1
    canonical = {
        (e.ref, e.hyp): digit[e.hyp] * base ** place[e.ref] for e in edges
    }
    rows, cols = len(refs), len(hyps)
    pairs = min(rows, cols)
    top4 = base**rows - 1
    top3, top2 = farthest, max(iou.values())
    unit4 = 1
    unit3 = pairs * top4 + 1
    unit2 = pairs * (top3 * unit3 + top4) + 1
    unit1 = pairs * (top2 * unit2 + top3 * unit3 + top4) + 1
    return {
        (e.ref, e.hyp): unit1
        + iou[(e.ref, e.hyp)] * unit2
        + (farthest - e.distance) * unit3
        + canonical[(e.ref, e.hyp)] * unit4
        for e in edges
    }


def _hungarian(cost: list[list[int]]) -> list[int]:
    """Affectation de coût minimal d'une matrice ``n × m`` (``n ≤ m``) d'entiers :
    la colonne de chaque ligne (algorithme des potentiels, ``O(n²m)``)."""
    n, m = len(cost), len(cost[0])
    # Plus grand que toute réduction possible : un entier, jamais un flottant
    # (un poids dépasse 2⁵³, et ``inf - entier géant`` déborde).
    inf = 1 + 2 * sum(abs(c) for row in cost for c in row)
    u, v = [0] * (n + 1), [0] * (m + 1)
    owner, way = [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        owner[0] = i
        j0 = 0
        slack = [inf] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = owner[j0], inf, 0
            for j in range(1, m + 1):
                if used[j]:
                    continue
                reduced = cost[i0 - 1][j - 1] - u[i0] - v[j]
                if reduced < slack[j]:
                    slack[j], way[j] = reduced, j0
                if slack[j] < delta:
                    delta, j1 = slack[j], j
            for j in range(m + 1):
                if used[j]:
                    u[owner[j]] += delta
                    v[j] -= delta
                else:
                    slack[j] -= delta
            j0 = j1
            if owner[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            owner[j0] = owner[j1]
            j0 = j1
    column = [0] * n
    for j in range(1, m + 1):
        if owner[j]:
            column[owner[j] - 1] = j - 1
    return column


def _solve(
    edges: list[_Edge], ref_keys: list[int], hyp_keys: list[int]
) -> list[tuple[int, int]]:
    """L'optimum d'**une** composante : ses paires ``(référence, hypothèse)``."""
    weight = _weights(edges, ref_keys, hyp_keys)
    rows = sorted({e.ref for e in edges})
    cols = sorted({e.hyp for e in edges})
    if len(rows) == 1 or len(cols) == 1:
        best = max(edges, key=lambda e: weight[(e.ref, e.hyp)])
        return [(best.ref, best.hyp)]
    swap = len(rows) > len(cols)
    if swap:
        rows, cols = cols, rows
    matrix = [[0] * len(cols) for _ in rows]
    for e in edges:
        a, b = (e.hyp, e.ref) if swap else (e.ref, e.hyp)
        matrix[rows.index(a)][cols.index(b)] = -weight[(e.ref, e.hyp)]
    chosen = _hungarian(matrix)
    pairs = []
    for index, column in enumerate(chosen):
        a, b = rows[index], cols[column]
        pair = (b, a) if swap else (a, b)
        if (pair[0], pair[1]) in weight:
            pairs.append(pair)
    return pairs


def match(
    refs: Sequence[Candidate],
    hyps: Sequence[Candidate],
    *,
    fixed: Sequence[tuple[int, int]] = (),
    admissible: Callable[[Box, Box], bool] | None = None,
) -> list[tuple[int, int]]:
    """L'appariement de **une** page : ``(indice référence, indice hypothèse)``,
    triés. ``fixed`` : les paires héritées (voir le module), reprises telles
    quelles. ``admissible`` : la règle des candidats, l'IoU ≥ 1/2 par défaut (voir
    le module). Les boîtes de ``refs`` et de ``hyps`` sont dans le même repère."""
    skip_ref = {i for i, _ in fixed}
    skip_hyp = {j for _, j in fixed}
    edges = _edges(refs, hyps, skip_ref, skip_hyp, admissible)
    ref_keys = _dense_ranks([_canonical_key(r) for r in refs])
    hyp_keys = _dense_ranks([_canonical_key(h) for h in hyps])
    pairs = list(fixed)
    for component in _components(edges):
        pairs.extend(_solve(component, ref_keys, hyp_keys))
    return sorted(pairs)


__all__ = [
    "Box",
    "Candidate",
    "common_factors",
    "intersection",
    "is_admissible",
    "match",
    "scale",
]
