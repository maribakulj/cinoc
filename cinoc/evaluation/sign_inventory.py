"""Inventaire des signes — repérer les conventions avant le chiffre (couche 3).

Un taux d'erreur confond deux écarts : une sortie qui **lit mal**, et une sortie qui
**écrit autrement** (l'apostrophe ``'`` contre ``’``, ``trois ;`` contre ``trois;``).
Le second est systématique, à sens unique et réparti sur le corpus ; le premier se
concentre ou se disperse sans direction. Cette analyse compte, dans la référence et
dans chaque sortie, les signes qui ne sont ni lettre, ni chiffre, ni blanc, et les
espaces collées à la ponctuation, puis **signale** ceux dont l'écart est à sens
unique, fréquent et réparti.

Une heuristique : la littérature n'en publie pas d'équivalent (``PLAN_CONVENTIONS``
§ 4, K2). Les seuils sont des constantes déclarées, écrites dans le payload ; un
signe signalé est une question posée au lecteur (convention ? défaut de la vérité
terrain ? défaut du moteur ?), jamais un verdict. Aucun signe n'est replié ici : les
métriques ne changent pas.

Le comptage porte sur les textes que la vue compare (profil appliqué par le
runner) : ce que le profil replie déjà n'apparaît donc pas.
"""

from __future__ import annotations

import unicodedata
from collections import Counter

from cinoc.evaluation.analysis import (
    Analysis,
    PipelineSign,
    SignInventoryPayload,
    SignRow,
    SignVerdict,
)

#: Un signe est signalé pour un pipeline quand son côté le plus fréquent compte au
#: moins ``MIN_COUNT`` occurrences, dans au moins ``MIN_DOCUMENTS`` documents, et
#: que ``(max + 1) / (min + 1) >= RATIO``. Choisis pour que ``_`` (127 occurrences
#: d'un moteur, dans 4 documents sur 820 : une erreur concentrée) ne passe pas, et
#: que l'apostrophe, le tiret cadratin ou l'espace avant ``;`` (des centaines
#: d'occurrences dans des dizaines de documents) passent.
MIN_COUNT = 20
MIN_DOCUMENTS = 10
RATIO = 8.0

#: Signes signalés gardés au payload (bornent sa taille, comme les autres analyses).
_MAX_SIGNS = 40

#: Espaces comptées dans les contextes de ponctuation (le saut de ligne n'en est pas).
_SPACES = "   "
#: Ponctuation qu'une espace précède, et ouvrants qu'une espace suit.
_BEFORE = ",;:!?.)]»"
_AFTER = "([«"


def sign_counts(text: str) -> Counter[str]:
    """Les signes d'un texte : chaque caractère hors lettre, chiffre et blanc, et
    les contextes d'espace ``␣<ponctuation>`` et ``<ouvrant>␣``.

    Une espace en début de texte, ou après une autre espace, n'est pas un contexte.
    """
    counts: Counter[str] = Counter()
    for i, char in enumerate(text):
        if char.isspace():
            if char in _SPACES and i > 0 and text[i - 1] not in _SPACES:
                if i + 1 < len(text) and text[i + 1] in _BEFORE:
                    counts["␣" + text[i + 1]] += 1
                if text[i - 1] in _AFTER and i + 1 < len(text):
                    counts[text[i - 1] + "␣"] += 1
            continue
        if unicodedata.category(char)[0] not in "LNZ":
            counts[char] += 1
    return counts


def _flagged(ref: int, hyp: int, larger_documents: int) -> bool:
    """La règle des seuils, sur les comptes d'un signe et les documents du côté
    le plus fréquent."""
    larger, smaller = max(ref, hyp), min(ref, hyp)
    return (
        larger >= MIN_COUNT
        and larger_documents >= MIN_DOCUMENTS
        and (larger + 1) / (smaller + 1) >= RATIO
    )


class SignInventoryCollector:
    """Accumule, par document, les signes de la référence et de chaque sortie.

    Un document revu (même pipeline, même document) remplace le précédent : il ne
    se compte pas deux fois. La référence se lit une fois par document, quel que
    soit le nombre de pipelines qui l'ont notée ; l'écart d'un pipeline se juge sur
    **ses** documents, pour qu'une unité en échec ne creuse pas un écart.
    """

    def __init__(self) -> None:
        self._reference: dict[str, Counter[str]] = {}
        self._outputs: dict[str, dict[str, Counter[str]]] = {}

    def observe(
        self, pipeline: str, document_id: str, reference: str, hypothesis: str
    ) -> None:
        if document_id not in self._reference:
            self._reference[document_id] = sign_counts(reference)
        self._outputs.setdefault(pipeline, {})[document_id] = sign_counts(hypothesis)

    def build(self, view: str) -> Analysis | None:
        """Payload ``sign_inventory`` de la vue ; ``None`` sans signe signalé."""
        pipelines = sorted(self._outputs)
        if not pipelines:
            return None
        rows: list[tuple[int, int, str, SignRow]] = []
        all_signs = set().union(*self._reference.values()) | set().union(
            *(c for docs in self._outputs.values() for c in docs.values())
        )
        for sign in sorted(all_signs):
            row = self._row(sign, pipelines)
            if row is not None:
                n_flag = sum(p.flagged for p in row.pipelines)
                peak = max([row.reference_count, *(p.count for p in row.pipelines)])
                rows.append((-n_flag, -peak, sign, row))
        if not rows:
            return None
        rows.sort(key=lambda r: r[:3])
        return Analysis(
            scope="corpus",
            view=view,
            payload=SignInventoryPayload(
                min_count=MIN_COUNT,
                min_documents=MIN_DOCUMENTS,
                ratio=RATIO,
                n_documents=len(self._reference),
                n_flagged=len(rows),
                pipelines=tuple(pipelines),
                signs=tuple(r[3] for r in rows[:_MAX_SIGNS]),
            ),
        )

    def _row(self, sign: str, pipelines: list[str]) -> SignRow | None:
        """La ligne d'un signe, ``None`` s'il n'est signalé pour aucun pipeline."""
        entries: list[PipelineSign] = []
        for pipeline in pipelines:
            docs = self._outputs[pipeline]
            hyp = [c[sign] for c in docs.values() if c[sign]]
            ref = [
                self._reference[d][sign] for d in docs if self._reference[d][sign]
            ]
            larger_documents = max(len(hyp), len(ref))
            entries.append(
                PipelineSign(
                    pipeline=pipeline,
                    count=sum(hyp),
                    documents=len(hyp),
                    flagged=_flagged(sum(ref), sum(hyp), larger_documents),
                )
            )
        flagged = [e for e in entries if e.flagged]
        if not flagged:
            return None
        ref_all = [c[sign] for c in self._reference.values() if c[sign]]
        verdict: SignVerdict
        if (
            all(e.count == 0 for e in entries)
            and sum(ref_all) >= MIN_COUNT
            and len(ref_all) >= MIN_DOCUMENTS
        ):
            verdict = "reference_only"
        elif len(flagged) >= 2:
            verdict = "several"
        else:
            verdict = "one"
        return SignRow(
            sign=sign,
            reference_count=sum(ref_all),
            reference_documents=len(ref_all),
            verdict=verdict,
            pipelines=tuple(entries),
        )


__all__ = [
    "MIN_COUNT",
    "MIN_DOCUMENTS",
    "RATIO",
    "SignInventoryCollector",
    "sign_counts",
]
