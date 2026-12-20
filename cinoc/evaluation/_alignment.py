"""Alignement optimal partagé (couche 3) — une seule source.

Le runner distribue à chaque collecteur le **même** ``(référence, hypothèse)``
normalisé. Tout ce qui, en couche 3, aligne deux séquences pour dire *quelles*
erreurs (taxonomie, hallucinations, confusions, mots manqués, modernisation,
pires lignes, WER) passe par ici, si bien qu'une analyse voit exactement les
éditions que compte la métrique affichée à côté (D-286). Le diff surligné
du rapport (couche 7, ``reports/text_diff``) lit :func:`opcodes` aussi : il
surligne les éditions du CER (D-287).

**Alignement de Levenshtein de coût minimal** (``rapidfuzz``, déjà dépendance
de la couche). ``difflib.SequenceMatcher``, utilisé auparavant par cinq
analyses, cherche le plus long bloc commun d'abord : ce n'est pas un
alignement de coût minimal, et sur un article bégayé il voyait deux lacunes et
trois insertions là où le WER voit une insertion.

**Égalités de coût.** Plusieurs alignements optimaux peuvent exister ;
``rapidfuzz`` en choisit un qui ne dépend que de l'égalité des éléments,
aveugle à leur ressemblance. Pour qu'il ne dépende pas non plus de ``hash()``
(une séquence de mots y est hachée élément par élément), les éléments sont
codés en entiers par ordre d'apparition : même résultat sous toute graine
``PYTHONHASHSEED``. C'est aussi le codage de jiwer, d'où les mêmes S, D et I.
Deux départages en découlent, chacun pour ses consommateurs :

- :func:`alignment` (taxonomie, hallucinations, mots manqués, modernisation —
  des analyses qui **nomment** des mots) réapparie par ressemblance les blocs
  d'éditions aux côtés inégaux, sans changer un seul compte ;
- :func:`aligned_to_reference` (lignes de F15, mots de la correction) garde le
  départage de ``rapidfuzz``, celui de la distribution par ligne (D-125).

Les confusions de caractères lisent l'alignement caractère du CER
(:func:`char_substitutions`) : au caractère, rien n'est réapparié.

**Comptes canoniques (K1, P1).** Les *métriques* ne lisent pas les comptes de
ce chemin : elles lisent :func:`canonical_counts`, les (S, D, I) de
l'alignement de coût minimal qui maximise S — des comptes, sans chemin. Sur
des ex æquo (« ab »/« ba » : (2, 0, 0) canonique, (0, 1, 1) ici), les analyses
qui nomment les éditions peuvent donc répartir S, D et I autrement que la
statistique de la métrique voisine ; jamais leur somme, la distance.

La forme du char-MER (comptes S/D/I canoniques, dénominateur ``H+S+D+I``
borné) est figée par ``tests/evaluation/test_char_mer_anchor``.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterator, Sequence
from functools import lru_cache
from typing import Literal

from rapidfuzz.distance import Levenshtein, Opcode

#: Au-delà de ce produit ``n × m`` des deux côtés d'un bloc d'éditions, le
#: départage par ressemblance (:func:`alignment`) est sauté : un tel bloc est
#: un texte méconnaissable, pas des mots mal lus, et le calcul y est
#: quadratique. Le départage de ``rapidfuzz`` reste alors.
_MAX_BLOCK_CELLS = 200_000


def _codes(
    reference: Sequence[Hashable], hypothesis: Sequence[Hashable]
) -> tuple[list[int], list[int]]:
    """Éléments codés en entiers par ordre d'apparition (indépendant de ``hash``)."""
    table: dict[Hashable, int] = {}
    ref = [table.setdefault(item, len(table)) for item in reference]
    hyp = [table.setdefault(item, len(table)) for item in hypothesis]
    return ref, hyp


def opcodes(
    reference: Sequence[Hashable], hypothesis: Sequence[Hashable]
) -> list[Opcode]:
    """Blocs ``equal``/``replace``/``delete``/``insert`` d'un alignement optimal.

    Une chaîne s'aligne au caractère, une liste à l'élément (mots, lignes). Un
    bloc ``replace`` a autant d'éléments des deux côtés : il s'apparie un à un.
    C'est l'alignement du WER ; ses comptes S/D/I sont ceux de jiwer.
    """
    if isinstance(reference, str) and isinstance(hypothesis, str):
        return list(Levenshtein.opcodes(reference, hypothesis))
    return list(Levenshtein.opcodes(*_codes(reference, hypothesis)))


#: Une case d'alignement : ``(i, j)`` apparie ``reference[i]`` et
#: ``hypothesis[j]`` (égaux ou substitués), ``(i, None)`` est une suppression,
#: ``(None, j)`` une insertion.
Pair = tuple[int | None, int | None]


def alignment(reference: Sequence[str], hypothesis: Sequence[str]) -> list[Pair]:
    """Alignement optimal élément par élément, dans l'ordre des deux séquences.

    Mêmes blocs et mêmes comptes S/D/I que :func:`opcodes` — donc que le WER.
    Seul change, dans un bloc d'éditions aux deux côtés inégaux, **quels**
    éléments restent sans vis-à-vis : ``rapidfuzz`` (coût unitaire, aveugle au
    contenu) les place selon l'ordre de son calcul, si bien que « ville » lu
    « vile » suivi de quatre mots ajoutés donnait « vile » pour inséré et
    « ville » ↔ « inondation » pour substitution. Ici, parmi ces
    appariements de même coût, on garde celui dont les paires se ressemblent le
    plus (somme des distances de Levenshtein normalisées, minimale) ; à
    ressemblance égale, celui de ``rapidfuzz`` — donc de jiwer.
    """
    pairs: list[Pair] = []
    for op in opcodes(reference, hypothesis):
        i0, i1, j0, j1 = op.src_start, op.src_end, op.dest_start, op.dest_end
        if op.tag in ("equal", "replace"):
            pairs.extend((i0 + k, j0 + k) for k in range(i1 - i0))
        elif op.tag == "delete":
            pairs.extend((i, None) for i in range(i0, i1))
        else:
            pairs.extend((None, j) for j in range(j0, j1))
    return _rematch_blocks(reference, hypothesis, pairs)


def _rematch_blocks(
    reference: Sequence[str], hypothesis: Sequence[str], pairs: list[Pair]
) -> list[Pair]:
    """Réapparie chaque bloc d'éditions (entre deux égalités) par ressemblance."""
    out: list[Pair] = []
    block: list[Pair] = []
    for pair in [*pairs, (None, None)]:
        i, j = pair
        is_equal = (
            i is not None and j is not None and reference[i] == hypothesis[j]
        )
        if pair != (None, None) and not is_equal:
            block.append(pair)
            continue
        if block:
            out.extend(_rematch(reference, hypothesis, block))
            block = []
        if pair != (None, None):
            out.append(pair)
    return out


def _rematch(
    reference: Sequence[str], hypothesis: Sequence[str], block: list[Pair]
) -> list[Pair]:
    """Le bloc réapparié : autant de paires, au moindre écart de contenu."""
    refs = [i for i, _ in block if i is not None]
    hyps = [j for _, j in block if j is not None]
    if (
        len(refs) == len(hyps)
        or not refs
        or not hyps
        or len(refs) * len(hyps) > _MAX_BLOCK_CELLS
    ):
        return block
    swap = len(refs) < len(hyps)
    long_, short = (hyps, refs) if swap else (refs, hyps)
    long_items = [hypothesis[k] if swap else reference[k] for k in long_]
    short_items = [reference[k] if swap else hypothesis[k] for k in short]
    original = {p for p in block if None not in p}
    n, m = len(long_), len(short)
    # cost[a][b] : long_[:a] aligné sur short[:b], tout short[:b] apparié
    # (b ≤ a) — (somme des distances, paires absentes de l'appariement de
    # ``rapidfuzz``) ; paired_here[a][b] : long_[a-1] y est apparié à short[b-1].

    def as_pair(a: int, b: int | None) -> Pair:
        """``(i, j)`` de l'élément ``long_[a]`` apparié à ``short[b]`` (ou seul)."""
        other = None if b is None else short[b]
        return (other, long_[a]) if swap else (long_[a], other)

    cost = [[(0.0, 0)] * (m + 1) for _ in range(n + 1)]
    paired_here = [[False] * (m + 1) for _ in range(n + 1)]
    for a in range(1, n + 1):
        for b in range(1, min(a, m) + 1):
            before = cost[a - 1][b - 1]
            distance = Levenshtein.normalized_distance(
                long_items[a - 1], short_items[b - 1]
            )
            paired = (
                before[0] + distance,
                before[1] + (as_pair(a - 1, b - 1) not in original),
            )
            # À égalité, apparier l'emporte (départage fixe, déterministe).
            if b == a or paired <= cost[a - 1][b]:
                cost[a][b], paired_here[a][b] = paired, True
            else:
                cost[a][b] = cost[a - 1][b]
    rematched: list[Pair] = []
    a, b = n, m
    while a > 0:
        if b > 0 and paired_here[a][b]:
            rematched.append(as_pair(a - 1, b - 1))
            b -= 1
        else:
            rematched.append(as_pair(a - 1, None))
        a -= 1
    rematched.reverse()
    return rematched


def aligned_to_reference(
    reference: Sequence[str], hypothesis: Sequence[str]
) -> list[str | None]:
    """Élément de l'hypothèse aligné sur chaque élément de la référence.

    ``None`` = élément de référence supprimé ; les éléments insérés de
    l'hypothèse ne figurent pas (la liste est indexée sur la référence). C'est
    l'appariement des lignes de F15 (distribution par ligne **et** pires
    lignes) et des mots de la correction : les blocs de :func:`opcodes`, tels
    que ``rapidfuzz`` les départage — sans le réappariement par ressemblance
    de :func:`alignment`, qui changerait la distribution par ligne (D-125)
    au-delà de cette tranche (D-286).
    """
    aligned: list[str | None] = [None] * len(reference)
    for op in opcodes(reference, hypothesis):
        if op.tag in ("equal", "replace"):
            for offset in range(op.src_end - op.src_start):
                aligned[op.src_start + offset] = hypothesis[op.dest_start + offset]
    return aligned


def _editops(
    reference: Sequence[Hashable], hypothesis: Sequence[Hashable]
) -> Iterator[tuple[str, int, int]]:
    """``(tag, position_réf, position_hyp)`` des éditions : au caractère pour une
    chaîne, à l'élément (graphème) pour une liste, codée comme :func:`opcodes`."""
    if isinstance(reference, str) and isinstance(hypothesis, str):
        ops = Levenshtein.editops(reference, hypothesis)
    else:
        ops = Levenshtein.editops(*_codes(reference, hypothesis))
    for op in ops:
        yield op.tag, op.src_pos, op.dest_pos


def char_substitutions(
    reference: Sequence[str], hypothesis: Sequence[str]
) -> Iterator[tuple[str, str]]:
    """``(attendu, produit)`` de chaque substitution de l'alignement caractère.

    Ce sont exactement les S du CER : le compte de :func:`char_counts`. Les
    arguments sont des chaînes (points de code) ou des listes de graphèmes
    (``character_unit``, D-453).
    """
    for tag, i, j in _editops(reference, hypothesis):
        if tag == "replace":
            yield reference[i], hypothesis[j]


def char_counts(
    reference: Sequence[str], hypothesis: Sequence[str]
) -> tuple[int, int, int]:
    """``(substitutions, suppressions, insertions)`` de l'alignement caractère."""
    substitutions = deletions = insertions = 0
    for tag, _, _ in _editops(reference, hypothesis):
        if tag == "replace":
            substitutions += 1
        elif tag == "delete":
            deletions += 1
        else:
            insertions += 1
    return substitutions, deletions, insertions


def matches_canonical(
    reference: Sequence[Hashable], hypothesis: Sequence[Hashable]
) -> bool:
    """La ventilation (S, D, I) de l'alignement :func:`opcodes` égale-t-elle les
    comptes canoniques ? Vrai sans ex æquo d'alignement ; faux sinon (« ab » →
    « ba » : (0, 1, 1) contre (2, 0, 0)). C'est ce que les analyses qui nomment
    les éditions publient (``matches_canonical_counts``) : elles ne prétendent
    pas décomposer les comptes d'une métrique quand leur ventilation diverge."""
    substitutions = deletions = insertions = 0
    for op in opcodes(reference, hypothesis):
        if op.tag == "replace":
            substitutions += op.src_end - op.src_start
        elif op.tag == "delete":
            deletions += op.src_end - op.src_start
        elif op.tag == "insert":
            insertions += op.dest_end - op.dest_start
    return (substitutions, deletions, insertions) == canonical_counts(
        reference, hypothesis
    )


@lru_cache(maxsize=32)
def _canonical(
    reference: tuple[int, ...] | str, hypothesis: tuple[int, ...] | str
) -> tuple[int, int, int]:
    d = int(Levenshtein.distance(reference, hypothesis))
    delta = len(hypothesis) - len(reference)
    # S = d − 2·min(D, I) − |Δ| : max S ⇔ min(D, I) minimal. Si l'alignement
    # de rapidfuzz a déjà min(D, I) = 0, il est canonique — la passe pondérée
    # (quadratique) n'est faite que s'il peut exister mieux.
    first_d = sum(
        1 for op in Levenshtein.editops(reference, hypothesis) if op.tag == "delete"
    )
    if min(first_d, first_d + delta) > 0:
        k = len(reference) + len(hypothesis) + 1
        weighted = int(
            Levenshtein.distance(reference, hypothesis, weights=(k, k, k - 1))
        )
        substitutions = k * d - weighted
    else:
        substitutions = d - abs(delta)
    deletions = (d - substitutions - delta) // 2
    return substitutions, deletions, deletions + delta


def canonical_counts(
    reference: Sequence[Hashable], hypothesis: Sequence[Hashable]
) -> tuple[int, int, int]:
    """(S, D, I) **canoniques** (P1, ``CONTRATS.md`` § 2.1 a) : parmi les
    alignements de coût minimal, celui qui maximise S.

    S + D + I = d et I − D = |h| − |r| ; maximiser S fixe donc les trois
    comptes. Avec K = |r| + |h| + 1, la distance pondérée W (insertion K,
    suppression K, substitution K − 1) vaut K·d − S_max : S = K·d − W. Vaut
    pour les caractères (chaînes) et les mots (listes, codées en entiers par
    ordre d'apparition). Ce sont des **comptes**, pas un chemin : les analyses
    qui nomment les éditions (confusions, taxonomie, diff) suivent
    l'alignement de :func:`opcodes`, dont D et I peuvent différer sur les ex
    æquo — jamais S + D + I.
    """
    if isinstance(reference, str) and isinstance(hypothesis, str):
        return _canonical(reference, hypothesis)
    ref, hyp = _codes(reference, hypothesis)
    return _canonical(tuple(ref), tuple(hyp))


def canonical_equal(
    reference: Sequence[Hashable], hypothesis: Sequence[Hashable]
) -> frozenset[int]:
    """Les rangs de ``hypothesis`` **alignés en égalité** par l'alignement canonique
    de M1 (O3) : la DP **lexicographique** de P1 — coût minimal, puis S maximal
    (poids : suppression et insertion K, substitution K − 1, K = |r| + |h| + 1) —,
    dont le chemin est **retracé depuis la fin** avec la préférence diagonale
    (égalité ou substitution), puis suppression (élément de la référence sauté),
    puis insertion. Jamais le chemin d'une bibliothèque : de mêmes comptes, deux
    chemins ne jugent pas les mêmes éléments justes sur des éléments répétés.

    Le suffixe commun s'aligne en égalité (le retour le prend : sa diagonale est
    toujours optimale) ; le reste se calcule dans la bande ``|i − j| ≤ d`` (d, la
    distance d'édition : un chemin de coût minimal n'en sort pas, ni aucune de ses
    variantes d'égal coût), en ``O(n·d)``."""
    n, m = len(reference), len(hypothesis)
    tail = 0
    while tail < min(n, m) and reference[n - 1 - tail] == hypothesis[m - 1 - tail]:
        tail += 1
    return frozenset(
        j for tag, _, j in canonical_path(reference, hypothesis) if tag == "equal"
    )


#: Un pas du chemin canonique : ``(tag, i, j)`` — ``equal`` et ``replace``
#: alignent ``reference[i]`` sur ``hypothesis[j]`` ; ``delete`` saute
#: ``reference[i]`` (``j`` : le rang de l'hypothèse où il manque) ; ``insert``
#: ajoute ``hypothesis[j]`` (``i`` : le rang de la référence avant lequel il
#: s'insère).
PathStep = tuple[Literal["equal", "replace", "delete", "insert"], int, int]


def canonical_path(
    reference: Sequence[Hashable], hypothesis: Sequence[Hashable]
) -> tuple[PathStep, ...]:
    """Le chemin **canonique** entier, dans l'ordre du texte : celui que
    retrace :func:`canonical_equal` (coût minimal, puis S maximal). Ses
    ``replace``, ``delete`` et ``insert`` comptés sont **exactement** les (S, D,
    I) de :func:`canonical_counts` — c'est ce qui permet de localiser chaque
    édition d'une statistique publiée sans en changer un compte."""
    n, m = len(reference), len(hypothesis)
    tail = 0
    while tail < min(n, m) and reference[n - 1 - tail] == hypothesis[m - 1 - tail]:
        tail += 1
    ref, hyp = list(reference[: n - tail]), list(hypothesis[: m - tail])
    path = _traced_path(ref, hyp)
    path += [("equal", len(ref) + k, len(hyp) + k) for k in range(tail)]
    return tuple(path)


def _traced_path(ref: list[Hashable], hyp: list[Hashable]) -> list[PathStep]:
    """Le chemin de la DP lexicographique, retracé depuis la fin puis remis à
    l'endroit ; vide si les deux côtés le sont."""
    n, m = len(ref), len(hyp)
    if not n or not m:
        return [("delete", i, 0) for i in range(n)] + [
            ("insert", 0, j) for j in range(m)
        ]
    n, m = len(ref), len(hyp)
    band = max(int(Levenshtein.distance(*_codes(ref, hyp))), abs(n - m))
    k = n + m + 1
    inf = 10**18
    lows = [max(0, i - band) for i in range(n + 1)]
    rows: list[list[int]] = []
    for i in range(n + 1):
        low, high = lows[i], min(m, i + band)
        row: list[int] = []
        for j in range(low, high + 1):
            if i == 0 or j == 0:
                row.append(max(i, j) * k)
                continue
            best = inf
            above, above_low = rows[i - 1], lows[i - 1]
            if 0 <= j - 1 - above_low < len(above):
                step = 0 if ref[i - 1] == hyp[j - 1] else k - 1
                best = above[j - 1 - above_low] + step
            if 0 <= j - above_low < len(above):
                best = min(best, above[j - above_low] + k)
            if j > low:
                best = min(best, row[-1] + k)
            row.append(best)
        rows.append(row)

    def at(i: int, j: int) -> int:
        index = j - lows[i]
        return rows[i][index] if 0 <= index < len(rows[i]) else inf

    i, j = n, m
    back: list[PathStep] = []
    while i > 0 and j > 0:
        here, same = at(i, j), ref[i - 1] == hyp[j - 1]
        if same and here == at(i - 1, j - 1):
            back.append(("equal", i - 1, j - 1))
            i, j = i - 1, j - 1
        elif not same and here == at(i - 1, j - 1) + k - 1:
            back.append(("replace", i - 1, j - 1))
            i, j = i - 1, j - 1
        elif here == at(i - 1, j) + k:
            back.append(("delete", i - 1, j))
            i -= 1
        else:
            back.append(("insert", i, j - 1))
            j -= 1
    back += [("delete", r, 0) for r in reversed(range(i))]
    back += [("insert", 0, h) for h in reversed(range(j))]
    return back[::-1]


def char_mer(reference: str, hypothesis: str) -> tuple[float, int, int]:
    """``(cmer, edits, dénominateur)`` — Match Error Rate caractère (SPEC_HIPE §4.1).

    ``cmer = (S+D+I) / (H+S+D+I)``, borné ``[0, 1]``, sur les comptes
    **canoniques** (:func:`canonical_counts`, ceux de la métrique ``cmer``) ;
    dénominateur ``H+S+D+I = len(reference) + insertions`` (l'alignement
    complet de la référence donne ``H+S+D = len(reference)``). Deux textes
    vides → ``(0.0, 0, 0)`` (l'analyse de correction ; la métrique, elle, dit
    « indéfini »).
    """
    substitutions, deletions, insertions = canonical_counts(reference, hypothesis)
    total = len(reference) + insertions
    edits = substitutions + deletions + insertions
    return (edits / total if total else 0.0), edits, total


__all__ = [
    "Pair",
    "PathStep",
    "canonical_counts",
    "canonical_equal",
    "canonical_path",
    "aligned_to_reference",
    "alignment",
    "char_counts",
    "char_mer",
    "char_substitutions",
    "matches_canonical",
    "opcodes",
]
