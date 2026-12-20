"""Métrique de **fidélité diplomatique** : ``rewrite_rate``.

Un modèle qui lit l'image peut réécrire l'orthographe — moderniser un imprimé
ancien (``donneroit`` → ``donnerait``), archaïser un moderne, « corriger » une
coquille que la transcription diplomatique garde (``ponr`` → ``pour``). Ce sont des
éditions d'un ou deux caractères, noyées dans le CER. Le corpus déclare des
**sondes** (``DocumentRef.probes``) : des formes vérifiées sur l'image et gardées
par la vérité terrain. La métrique donne la part des occurrences de sonde que la
sortie n'a **pas** copiées (idée de FaithC4, 2026).

Règle de lecture, sur les textes de la vue (déjà normalisés, forme de sonde
comprise) : chaque occurrence de la forme dans la référence (de gauche à droite,
sans chevauchement) est située dans l'alignement caractère (``rapidfuzz``,
:func:`cinoc.evaluation._alignment.opcodes`) ; la **portion d'hypothèse alignée** sur
ces caractères doit être identique à la forme. Une portion différente — une lettre
changée, un mot omis, un caractère inséré au milieu — est une réécriture.

Limite : l'alignement est un alignement de coût minimal parmi d'autres ; une erreur
voisine de la sonde peut déplacer une frontière d'un caractère. Le compte est donc
une mesure de sondes **choisies par une personne**, à lire avec leur nombre.
"""

from __future__ import annotations

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.evaluation import MetricCategory, MetricUnit
from cinoc.evaluation import statistics as st
from cinoc.evaluation._alignment import opcodes
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.metric import DocumentMetric, document_metric
from cinoc.evaluation.statistics import Proportion


def occurrences(reference: str, form: str) -> list[int]:
    """Positions de départ des occurrences de ``form`` dans ``reference``, de gauche
    à droite et sans chevauchement (une forme vide n'en a aucune)."""
    found: list[int] = []
    if not form:
        return found
    start = reference.find(form)
    while start != -1:
        found.append(start)
        start = reference.find(form, start + len(form))
    return found


def _boundaries(reference: str, hypothesis: str) -> tuple[list[int], list[int]]:
    """Pour chaque caractère de la référence, où commence et où finit sa portion
    d'hypothèse alignée. Une suppression est une portion vide ; une insertion entre
    deux caractères n'appartient à aucun des deux, mais à l'intérieur d'une forme
    elle est dans sa portion."""
    begins = [0] * len(reference)
    ends = [0] * len(reference)
    for op in opcodes(reference, hypothesis):
        tag, i1, i2 = op.tag, op.src_start, op.src_end
        j1, j2 = op.dest_start, op.dest_end
        if tag == "insert":
            continue
        width = j2 - j1
        for offset, i in enumerate(range(i1, i2)):
            if tag == "equal":
                begins[i], ends[i] = j1 + offset, j1 + offset + 1
            elif tag == "delete":
                begins[i] = ends[i] = j1
            else:
                begins[i] = j1 + min(offset, width)
                ends[i] = j2 if i == i2 - 1 else j1 + min(offset + 1, width)
    return begins, ends


def rewrite_counts(
    reference: str, hypothesis: str, forms: tuple[str, ...]
) -> Proportion:
    """(occurrences réécrites, occurrences) de ``forms`` dans ``reference``."""
    begins, ends = _boundaries(reference, hypothesis)
    rewritten = total = 0
    for form in forms:
        for start in occurrences(reference, form):
            total += 1
            stop = start + len(form)
            if hypothesis[begins[start] : ends[stop - 1]] != form:
                rewritten += 1
    return Proportion(count=rewritten, total=total)


@document_metric(
    name="rewrite_rate",
    finalize=st.proportion,
    terms=st.proportion_terms,
    input_types=(ArtifactType.RAW_TEXT, ArtifactType.RAW_TEXT),
    category=MetricCategory.EXPLORATORY,
    unit=MetricUnit.PROBE,
    description=(
        "Taux de réécriture : part des occurrences de sondes de fidélité "
        "(formes diplomatiques vérifiées) que la sortie n'a pas copiées."
    ),
    higher_is_better=False,
    tags=frozenset({"text", "philology", "alignment", "faithfulness"}),
)
def rewrite_rate(ctx: DocContext) -> Proportion | None:
    """``None`` quand le document ne déclare aucune sonde (hors des attendus)."""
    if not isinstance(ctx.reference, str) or not isinstance(ctx.hypothesis, str):
        raise EvaluationError(
            "rewrite_rate : reference et hypothesis doivent être du texte."
        )
    if not ctx.probes:
        return None
    return rewrite_counts(
        ctx.reference, ctx.hypothesis, tuple(p.form for p in ctx.probes)
    )


#: Métriques de fidélité diplomatique (sondes déclarées par le corpus).
REWRITE_METRICS: tuple[DocumentMetric, ...] = (rewrite_rate,)

__all__ = ["REWRITE_METRICS", "occurrences", "rewrite_counts", "rewrite_rate"]
