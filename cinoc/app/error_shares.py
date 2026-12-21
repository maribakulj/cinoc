"""La part de chaque type d'erreur dans le taux, calculée au run (couche 6, K4b).

``cinoc errors rates`` rend ces parts, mais après ``cinoc errors build`` : un index
sur disque, relu. Ni ``RunResult`` ni le rapport (couche 7, qui ne lit que lui) ne
portaient donc la part d'une convention dans un taux. Ce module la range **au run**,
dans l'analyse ``error_shares``, depuis les mêmes textes notés (``scored_sink``,
D-406) : aucun index, aucun cache de plus, aucune seconde mesure.

**Ce n'est pas une nouvelle mesure.** Les occurrences sont les blocs d'éditions de
l'alignement canonique que lit l'index (``evaluation.occurrences``), classées par les
mêmes règles (``error_types.yaml``, même lexique de mots de la VT). Leurs éditions
retombent, à l'unité, sur la statistique publiée de chaque document, ou le calcul
est refusé : le taux sans les conventions est celui de ``cinoc errors rates
--without-nature convention``. Demandée par son nom ou en mode détaillé ; le mode
rapide, défaut, ne la calcule pas (D-313).

Une unité publiée **sans texte noté** (un échec noté comme une page vide sous
``failure_policy: empty_page`` : la notation n'a comparé aucun texte) n'a pas
d'occurrence à ranger : elle reste hors des parts et le payload la compte
(``missing_documents``), pour que le rapport le dise.

Les vues lues sont celles de l'index (``indexed_metrics``) qui notent ``cer``. Une
vue **au graphème** (le défaut, D-455) l'est tant qu'aucun texte noté n'a de
graphème de plusieurs points de code : alors graphèmes et points de code sont les
mêmes suites, l'alignement et les comptes aussi. Sinon (``uͤ``, ``q̃``…) les
éditions, comptées en graphèmes, ne sommeraient pas avec des occurrences en points
de code : la vue est **exclue**, et son payload le dit (``excluded``), au lieu de
disparaître du rapport.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from cinoc.app._indexed_unit import UnitKey, truth_words, word_pair
from cinoc.app.error_types import ErrorTypes, load_error_types
from cinoc.app.indexed_metrics import INDEXED_METRIC, indexed_metrics
from cinoc.domain.errors import CinocError
from cinoc.domain.evaluation import DEFAULT_TRUNCATION_THRESHOLD
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.analysis import (
    Analysis,
    ErrorSharesPayload,
    ErrorTypeCount,
    ErrorTypeInfo,
    PipelineErrorShares,
)
from cinoc.evaluation.context import ScoredLayouts, ScoredSink, ScoredTexts
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.occurrences import check_counts, occurrences
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.runner import TOUTES_LES_ANALYSES
from cinoc.evaluation.statistics import EditCounts
from cinoc.formats.text import graphemes

#: Le ``kind`` de l'analyse : le nom que la spec ou ``--analyses`` lui donne.
KIND = "error_shares"


class ErrorSharesError(CinocError):
    """Les occurrences d'une unité ne retombent pas sur la statistique publiée."""


def requested(spec: RunSpec) -> bool:
    """La spec demande-t-elle ``error_shares`` : par son nom, ou en mode détaillé
    (``"toutes"``) ? Le mode rapide, défaut, ne la demande pas."""
    analyses = spec.evaluation.analyses
    return analyses == TOUTES_LES_ANALYSES or (
        analyses is not None and KIND in analyses
    )


@dataclass
class _Tally:
    """Ce que cumule un pipeline d'une vue."""

    documents: int = 0
    missing: int = 0
    reference_length: int = 0
    edits: int = 0
    truncated: int = 0
    occurrences: Counter[str] = field(default_factory=Counter)
    type_edits: Counter[str] = field(default_factory=Counter)


class ErrorSharesCollector:
    """Reçoit les textes notés pendant le run, puis range les parts d'erreurs dans
    son ``RunResult``. Inerte (ne garde rien, ne change rien) si la spec ne demande
    pas l'analyse."""

    def __init__(self, spec: RunSpec) -> None:
        views = {v.name: v for v in spec.evaluation.views}
        self._views = {
            name
            for name, metric in indexed_metrics(spec).items()
            if metric == INDEXED_METRIC
        }
        self._grapheme = {
            name for name in self._views if views[name].character_unit == "grapheme"
        }
        #: Les vues au graphème dont un texte noté a un graphème composé.
        self._multi: set[str] = set()
        self.active = requested(spec) and bool(self._views)
        declared = spec.evaluation.risk_profile
        self._threshold = (
            DEFAULT_TRUNCATION_THRESHOLD
            if declared is None
            else declared.truncation_threshold
        )
        self._reference = None if declared is None else declared.reference_pipeline
        self._pipelines = tuple(p.name for p in spec.pipelines)
        self._texts: dict[UnitKey, ScoredTexts] = {}

    def sink(self, inner: ScoredSink | None) -> ScoredSink | None:
        """Le puits de textes notés du run : ``inner`` (s'il y en a un) y est
        transmis tel quel ; sans demande, c'est ``inner``, rien de plus."""
        if not self.active:
            return inner

        def keep(scored: ScoredTexts | ScoredLayouts) -> None:
            if isinstance(scored, ScoredTexts) and scored.view in self._views:
                self._texts[(scored.view, scored.pipeline, scored.document)] = scored
                if scored.view in self._grapheme and any(
                    not text.isascii() and len(graphemes(text)) != len(text)
                    for text in (scored.reference, scored.hypothesis)
                ):
                    self._multi.add(scored.view)
            if inner is not None:
                inner(scored)

        return keep

    def apply(self, result: RunResult) -> RunResult:
        """``result`` avec une analyse ``error_shares`` par vue lue ; inchangé sans
        demande."""
        if not self.active:
            return result
        types = load_error_types()
        words = truth_words(self._texts, {})
        tallies: dict[str, dict[str, _Tally]] = {}
        for document in result.documents:
            key = (document.view, document.pipeline, document.document_id)
            for score in document.scores:
                if (
                    score.metric == INDEXED_METRIC
                    and isinstance(score.stat, EditCounts)
                    and score.applicability == "applicable"
                    and document.view in self._views
                    and document.view not in self._multi
                ):
                    tally = tallies.setdefault(key[0], {}).setdefault(key[1], _Tally())
                    scored = self._texts.get(key)
                    if scored is None:
                        # Un échec noté comme une page vide : aucun texte comparé.
                        tally.missing += 1
                        continue
                    self._count(tally, key, scored, score.stat, types, words[key[0]])
        made = tuple(
            Analysis(scope="corpus", view=view, payload=self._payload(per, types))
            for view, per in sorted(tallies.items())
        ) + tuple(
            Analysis(scope="corpus", view=view, payload=self._excluded(types))
            for view in sorted(self._multi)
        )
        if not made:
            return result
        merged = sorted(
            (*result.analyses, *made),
            key=lambda a: (a.view, a.payload.kind, getattr(a.payload, "metric", "")),
        )
        return result.model_copy(update={"analyses": tuple(merged)})

    def _count(
        self,
        tally: _Tally,
        key: UnitKey,
        scored: ScoredTexts,
        stat: EditCounts,
        types: ErrorTypes,
        words: frozenset[str],
    ) -> None:
        found = occurrences(scored.reference, scored.hypothesis)
        try:
            check_counts(found, stat)
        except EvaluationError as exc:
            raise ErrorSharesError(
                f"vue {key[0]!r}, pipeline {key[1]!r}, document {key[2]!r} : {exc}"
            ) from exc
        for occurrence in found:
            kind = types.classify(
                occurrence,
                word_pair(occurrence, (scored.reference, scored.hypothesis), words),
            )
            tally.occurrences[kind] += 1
            tally.type_edits[kind] += (
                occurrence.substitutions + occurrence.deletions + occurrence.insertions
            )
        tally.documents += 1
        tally.reference_length += stat.reference_length
        tally.edits += stat.substitutions + stat.deletions + stat.insertions
        if scored.reference and len(scored.hypothesis) < self._threshold * len(
            scored.reference
        ):
            tally.truncated += 1

    def _excluded(self, types: ErrorTypes) -> ErrorSharesPayload:
        """Le payload d'une vue au graphème exclue : rien de rangé, la raison dite."""
        return ErrorSharesPayload(
            metric=INDEXED_METRIC,
            types_digest=types.digest,
            truncation_threshold=self._threshold,
            reference_pipeline=None,
            excluded="grapheme",
        )

    def _payload(
        self, per_pipeline: dict[str, _Tally], types: ErrorTypes
    ) -> ErrorSharesPayload:
        order = [p for p in self._pipelines if p in per_pipeline]
        order += sorted(set(per_pipeline) - set(order))
        used = sorted({kind for p in per_pipeline.values() for kind in p.occurrences})
        fr, en = types.labels("fr"), types.labels("en")
        return ErrorSharesPayload(
            metric=INDEXED_METRIC,
            types_digest=types.digest,
            truncation_threshold=self._threshold,
            reference_pipeline=self._reference if self._reference in order else None,
            types=tuple(
                ErrorTypeInfo(
                    error_type=kind,
                    nature=types.nature(kind),
                    label_fr=fr[kind],
                    label_en=en[kind],
                )
                for kind in used
            ),
            pipelines=tuple(
                PipelineErrorShares(
                    pipeline=name,
                    documents=per_pipeline[name].documents,
                    missing_documents=per_pipeline[name].missing,
                    reference_length=per_pipeline[name].reference_length,
                    edits=per_pipeline[name].edits,
                    truncated_documents=per_pipeline[name].truncated,
                    types=tuple(
                        ErrorTypeCount(
                            error_type=kind,
                            occurrences=per_pipeline[name].occurrences[kind],
                            edits=edits,
                        )
                        for kind, edits in sorted(
                            per_pipeline[name].type_edits.items(),
                            key=lambda item: (-item[1], item[0]),
                        )
                    ),
                )
                for name in order
            ),
        )


__all__ = ["KIND", "ErrorSharesCollector", "ErrorSharesError", "requested"]
