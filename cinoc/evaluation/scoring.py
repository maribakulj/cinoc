"""Notation **par document** (couche 3) : statistique, scalaire et axes.

Pour chaque (pipeline × document × métrique) d'une vue, la statistique
suffisante de la métrique (``evaluation.statistics``), son scalaire finalisé
et les trois axes de l'observation (``CONTRATS.md`` § 2.1 b) :

- **applicabilité** — la vérité terrain du document alimente-t-elle la
  métrique, la voit-elle (``applicable`` · ``no_ground_truth`` ·
  ``not_transcribed`` · ``not_in_view`` · ``level_absent``). ``not_in_view`` est
  une propriété du **pipeline** (``declares_view``) : lue sur les types de sortie
  déclarés de ses étapes, jamais sur ce qu'une unité a produit (D1) ;
- **disponibilité** — la sortie existe-t-elle et se lit-elle dans le type de
  la métrique (``available`` · ``output_missing`` · ``output_unreadable`` ·
  ``gt_unreadable`` · ``step_failed`` · ``step_cancelled`` ·
  ``step_not_reached``). La disponibilité se lit sur **l'étape que la vue note** :
  son record a échoué (``step_failed``), a été interrompu (``step_cancelled``), ou
  n'existe pas parce qu'une étape amont a échoué (``step_not_reached``) ; l'échec
  d'une étape **aval** ne la touche pas (F2). Une unité attendue dont la sortie
  est inexploitable (échec, délai, sortie absente **ou illisible**) porte sa
  statistique « sortie vide » (``stat_vide``), qui entre dans la qualité
  opérationnelle (D2, D3) ;
- **validité** — est-elle entière (``valid`` · ``partial_output`` ·
  ``truncated_output``). L'état d'exécution est **lu** (les lignes d'étape de
  ``DocumentUsage``, déclarées par l'étape et portées par son ``StepRecord``) : il
  n'est jamais reconstruit d'après les textes (§ 2.1 f).

Une page à référence vide est applicable, disponible et valide : sa
statistique existe (ses insertions entrent au micro), son scalaire est
indéfini (``zero_denominator``). Par défaut, la statistique n'est présente que
si les axes 1 à 3 sont au vert ; une sortie partielle ou tronquée garde la
sienne dans ``stat_partielle`` ; sous ``empty_page``, elle est notée telle que
produite et un échec comme une sortie vide. Normalisation de la vue appliquée
symétriquement GT/hyp ; la référence est chargée **une fois** par document et
signature (``ReferenceProbe``), partagée par tous les pipelines. Le runner
(``evaluation.runner``) agrège.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, FidelityProbe, GroundTruthRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.layout import CanonicalLayout, ResolvedTextLevel
from cinoc.domain.pipeline import PipelineSpec
from cinoc.domain.usage import UnitOutcome
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.exclusions import without_zones, zones_of
from cinoc.evaluation.metric import DocumentMetric, Observation, observe
from cinoc.evaluation.ner import EntitySet
from cinoc.evaluation.projectors import get_projector, projection_qualifiers
from cinoc.evaluation.regions import localization_qualifiers
from cinoc.evaluation.registry import MetricRegistry
from cinoc.evaluation.representations import (
    load_representation,
    prepare,
    prepare_text,
)
from cinoc.evaluation.result import (
    Applicability,
    Availability,
    DocumentUsage,
    MetricScore,
    Qualifier,
    Validity,
)
from cinoc.evaluation.statistics import Counts
from cinoc.formats.exclusions import ExclusionZones

logger = logging.getLogger(__name__)

#: Signature d'entrée d'une métrique : ``(type_référence, type_hypothèse)``.
_Signature = tuple[ArtifactType, ArtifactType]

#: Types **inter-changeables au niveau représentation** : tous chargés en ``str``.
#: Un candidat ``CORRECTED_TEXT`` est donc noté par une métrique ``RAW_TEXT`` sans
#: projection (les post-corrections LLM passent telles quelles).
_TEXT_LIKE = frozenset({ArtifactType.RAW_TEXT, ArtifactType.CORRECTED_TEXT})


def metric_of(registry: MetricRegistry, name: str) -> DocumentMetric:
    """La métrique ``name`` du registre ; inconnue → ``EvaluationError``."""
    metric = registry.document_metric(name)
    if metric is None:
        raise EvaluationError(f"métrique inconnue : {name!r}.")
    return metric


def _observed(
    name: str,
    observation: Observation | None,
    axes: tuple[Applicability, Availability, Validity],
    *,
    noted: bool,
    empty: Counts | None,
    qualifiers: tuple[Qualifier, ...] = (),
) -> MetricScore:
    """``MetricScore`` par document : l'observation et ses trois axes.

    ``noted`` : l'observation entre dans ``stat`` et ``value`` (axes au vert, ou
    politique ``empty_page``). Sinon, sa statistique est gardée à part
    (``stat_partielle``) quand la sortie est partielle ou tronquée, et dropée
    sinon (un échec n'a rien produit). ``empty`` : la statistique « sortie
    vide » d'une unité sans sortie exploitable, **toujours** publiée (``stat_vide``)
    — c'est ce qui entre dans la qualité opérationnelle, et ce qui la rend
    recalculable depuis le JSON (D3).
    """
    applicability, availability, validity = axes
    base = MetricScore(
        metric=name,
        applicability=applicability,
        availability=availability,
        validity=validity,
        stat_vide=empty,
        qualifiers=qualifiers,
    )
    if observation is None:
        return base
    if noted:
        return base.model_copy(
            update={
                "value": observation.value,
                "stat": observation.stat,
                "scalar_reason": observation.scalar_reason,
                "untruncated_error_rate": observation.untruncated_error_rate,
                # ``stat_partielle`` porte ce qui a été **produit et lu** (N5) :
                # une sortie inexploitable n'a rien produit de lisible — sa
                # statistique est la « sortie vide », déjà dans ``stat_vide``.
                "stat_partielle": (
                    observation.stat
                    if validity != "valid" and empty is None
                    else None
                ),
            }
        )
    return base.model_copy(update={"stat_partielle": observation.stat})


def _empty_hypothesis(hypothesis_type: ArtifactType) -> object | None:
    """Hypothèse **vide** du type : ce qu'aurait rendu un moteur sans sortie."""
    if hypothesis_type in _TEXT_LIKE:
        return ""
    if hypothesis_type is ArtifactType.LAYOUT:
        return CanonicalLayout()
    if hypothesis_type is ArtifactType.ENTITIES:
        return EntitySet(text="", entities=())
    return None


class ReferenceProbe:
    """Ce que dit la **référence** d'un document, indépendamment du pipeline.

    Chargée, projetée et préparée **une fois** par signature, partagée par tous
    les pipelines de la vue. Sert l'applicabilité (axe 1), la statistique d'une
    **sortie vide** (``empty_statistic`` : un échec noté comme une page vide, la
    mesure de la référence face à rien) et D^M : « la référence définit-elle le
    scalaire ? » ne dépend d'aucune sortie (R5).
    """

    def __init__(
        self, view: EvaluationView, document: DocumentRef, registry: MetricRegistry
    ) -> None:
        self.view = view
        self.document = document
        self._registry = registry
        self._references: dict[ArtifactType, object | None] = {}
        self._qualifiers: dict[ArtifactType, tuple[Qualifier, ...]] = {}
        self._empties: dict[str, Counts | None] = {}
        self._zones: dict[ArtifactType, ExclusionZones | None] = {}
        self._raw: dict[ArtifactType, str] = {}

    def applicability(self, metric: DocumentMetric) -> Applicability:
        """``applicable`` si la vérité terrain du document alimente la métrique.

        C'est ce qui sépare un échec (l'unité aurait été notée) d'un cas que la
        métrique ne couvre de toute façon pas. Une vérité terrain déclarée
        ``not_transcribed`` sort des attendus : ce n'est pas une page blanche.
        """
        resolved = _resolve_ground_truth(
            self.document, self.view, metric.input_types[0]
        )
        if resolved is None:
            return "no_ground_truth"
        if resolved[0].status == "not_transcribed":
            return "not_transcribed"
        if (zones := self.zones(metric.input_types[0])) and zones.refused:
            return "gt_refused"
        return "applicable"

    def reference(self, reference_type: ArtifactType) -> object | None:
        """Référence chargée, projetée et préparée comme au scoring, ou ``None``.

        Gardée pour tous les pipelines, **sauf** une mise en page : lourde, elle
        est relue par pipeline (comme avant) plutôt que gardée pour tout le
        corpus en mémoire.
        """
        return self.reference_and_raw(reference_type)[0]

    def reference_and_raw(self, reference_type: ArtifactType) -> tuple[object, object]:
        """La référence préparée, et la même avant le profil (zones exclues ôtées)."""
        if reference_type in self._references:
            return self._references[reference_type], self._raw.get(reference_type)
        raw = self._load(reference_type)
        reference = None if raw is None else prepare(raw, self.view)
        if not isinstance(raw, CanonicalLayout):
            self._references[reference_type] = reference
            if isinstance(raw, str):
                self._raw[reference_type] = raw
        return reference, raw

    def _load(self, reference_type: ArtifactType) -> object | None:
        """La référence projetée, zones exclues retirées, **avant** le profil."""
        resolved = _resolve_ground_truth(self.document, self.view, reference_type)
        if resolved is None:
            return None
        ground_truth, native_type = resolved
        try:
            zones = zones_of(ground_truth.exclusions)
            projected, self._qualifiers[reference_type] = _project_side(
                ground_truth.uri, native_type, reference_type, self.view, zones
            )
        except EvaluationError as exc:
            # Une VT illisible est un fait du document (``gt_unreadable``), pas
            # la perte du run : la couverture le dit.
            logger.warning(
                "[scoring] vérité terrain illisible (%s) : %s",
                self.document.id,
                exc,
            )
            return None
        return projected

    def zones(self, reference_type: ArtifactType) -> ExclusionZones | None:
        """Les zones exclues de la VT de ``reference_type`` (D-322), ou ``None`` ;
        illisibles : ``None`` ici, la VT sera ``gt_unreadable`` au chargement."""
        if reference_type not in self._zones:
            resolved = _resolve_ground_truth(self.document, self.view, reference_type)
            try:
                uri = None if resolved is None else resolved[0].exclusions
                self._zones[reference_type] = zones_of(uri)
            except EvaluationError:
                self._zones[reference_type] = None
        return self._zones[reference_type]

    def qualifiers(self, reference_type: ArtifactType) -> tuple[Qualifier, ...]:
        """Les étiquettes de la projection de la référence chargée (``reference``
        d'abord) : ``order_by_id`` quand elle a rangé un membre sans géométrie."""
        return self._qualifiers.get(reference_type, ())

    def probes(self) -> tuple[FidelityProbe, ...]:
        """Les sondes de fidélité du document, préparées comme la référence : leur
        forme passe par le profil de la vue (D-452)."""
        return tuple(
            p.model_copy(update={"form": prepare_text(p.form, self.view)})
            for p in self.document.probes
        )

    def empty_statistic(self, metric: DocumentMetric) -> Counts | None:
        """La statistique de la référence face à une sortie **vide** du type
        noté (toute la référence en suppressions), ``None`` si la métrique n'en
        définit pas : on ne fabrique pas de comptes."""
        if metric.name not in self._empties:
            reference_type, hypothesis_type = metric.input_types
            reference = self.reference(reference_type)
            empty = _empty_hypothesis(hypothesis_type)
            observation = (
                metric.fn(
                    DocContext(
                        document_id=self.document.id,
                        reference=reference,
                        hypothesis=empty,
                        partial=True,
                        probes=self.probes() if isinstance(reference, str) else (),
                        character_unit=self.view.character_unit,
                    )
                )
                if reference is not None and empty is not None
                else None
            )
            self._empties[metric.name] = (
                None if observation is None else observation.stat
            )
        return self._empties[metric.name]


@dataclass(frozen=True)
class UnitScores:
    """Les scores d'une unité (pipeline × document) sous une vue.

    ``operational`` : la statistique de chaque métrique (alignée sur
    ``view.metric_names``) dans la qualité **opérationnelle** — la sortie telle
    que produite (complète, partielle ou tronquée), ou une sortie vide pour une
    unité sans sortie ; ``None`` quand rien n'est notable. ``text_context`` /
    ``entity_context`` : les contextes que les collecteurs d'analyse
    consomment, seulement quand la sortie est **à analyser** (complète, ou
    notée sous ``empty_page``).
    """

    scores: tuple[MetricScore, ...]
    operational: tuple[Counts | None, ...]
    text_context: DocContext | None
    entity_context: DocContext | None
    #: La mise en page notée (``region_types``, D-326), aux mêmes conditions.
    layout_context: DocContext | None = None


def score_unit(
    view: EvaluationView,
    probe: ReferenceProbe,
    candidate: Artifact | None,
    in_view: bool,
    outcome: UnitOutcome,
    lost: Availability | None,
    registry: MetricRegistry,
    empty_page: bool,
    inherited: bool = False,
    layout_text_level: ResolvedTextLevel = "present",
) -> UnitScores:
    """Note une unité : statistique, axes, et statistique opérationnelle.

    ``outcome`` et ``lost`` : l'état d'exécution **déclaré** de l'étape que la
    vue note (``view_outcome``, ``lost_availability``), lu tel quel : ``lost``
    est la disponibilité d'une étape qui n'a rien produit (``step_failed``,
    ``step_cancelled``, ``step_not_reached``), ``None`` sinon. ``in_view`` :
    faux quand le **pipeline** ne déclare aucun type candidat de la vue
    (``declares_view``) — ``not_in_view`` est une propriété du pipeline, jamais
    de ce qu'une unité a produit ou non : ses échecs n'y changent rien (D1).
    ``inherited`` : la mise en page de l'étape notée descend de la vérité terrain
    (``StepLine.layout_inherited``) : les métriques de segmentation y sont
    ``regions_inherited``, et les autres le savent (``DocContext.inherited``).
    ``layout_text_level`` : le niveau texte déclaré de l'étape notée.
    """
    failed = lost is not None
    validity: Validity = (
        "partial_output"
        if outcome == "partial"
        else "truncated_output"
        if outcome == "truncated"
        else "valid"
    )
    # Représentation chargée + normalisée une seule fois par signature, partagée
    # par toutes les métriques qui la consomment (CER/WER/MER). Les contextes
    # **texte** et **entités** sont aussi renvoyés : les collecteurs (confusions,
    # pires lignes, NER) les consomment sans recharger ni renormaliser.
    contexts: dict[
        _Signature, tuple[DocContext | None, Availability, tuple[Qualifier, ...]]
    ] = {}
    scores: list[MetricScore] = []
    operational: list[Counts | None] = []
    for name in view.metric_names:
        metric = metric_of(registry, name)
        applicability = probe.applicability(metric)
        if not in_view:
            applicability = "not_in_view"
        elif inherited and metric.segmentation and applicability == "applicable":
            applicability = "regions_inherited"
        availability: Availability
        observation: Observation | None = None
        qualifiers: tuple[Qualifier, ...] = ()
        if lost is not None:
            availability = lost
        elif candidate is None:
            availability = "output_missing"
        elif candidate.uri is None:
            availability = "output_missing"
        elif applicability != "applicable":
            availability = "available"
        else:
            signature = metric.input_types
            if signature not in contexts:
                contexts[signature] = _context_for(
                    probe,
                    candidate,
                    signature,
                    partial=validity != "valid",
                    inherited=inherited,
                    layout_text_level=layout_text_level,
                )
            context, availability, qualifiers = contexts[signature]
            if context is not None and metric.structure:
                qualifiers = _with_localization(qualifiers, context)
            observation = None if context is None else metric.fn(context)
            if context is not None and observation is None:
                # Niveau absent (``CLAUDE.md`` §3) : la métrique n'a rien à lire.
                applicability = "level_absent"
        applicable = applicability == "applicable"
        # Aucune sortie **exploitable** : l'exécution n'a rien rendu, ou ce
        # qu'elle a rendu ne se lit pas. Une sortie illisible est un échec de
        # production, notée comme une sortie vide, jamais mieux (D2, Q1).
        nothing_produced = availability in (
            "step_failed",
            "step_cancelled",
            "step_not_reached",
            "output_missing",
            "output_unreadable",
        )
        empty = (
            probe.empty_statistic(metric)
            if applicable and nothing_produced
            else None
        )
        stat = empty if observation is None else observation.stat
        operational.append(stat if applicable else None)
        if observation is None and empty is not None:
            # Sans sortie : ``empty_page`` la note comme une page vide, sous ce
            # nom ; par défaut, rien n'est noté.
            observation = observe(empty, metric.finalize) if empty_page else None
        scores.append(
            _observed(
                name,
                observation,
                (applicability, availability, validity),
                noted=validity == "valid" or empty_page,
                empty=empty,
                qualifiers=qualifiers,
            )
        )
    analyse = not failed and (validity == "valid" or empty_page)
    text_context = contexts.get((ArtifactType.RAW_TEXT, ArtifactType.RAW_TEXT))
    entity_context = contexts.get((ArtifactType.ENTITIES, ArtifactType.ENTITIES))
    layout_context = contexts.get((ArtifactType.LAYOUT, ArtifactType.LAYOUT))
    return UnitScores(
        scores=tuple(scores),
        operational=tuple(operational),
        text_context=(
            text_context[0] if analyse and text_context is not None else None
        ),
        entity_context=(
            entity_context[0] if analyse and entity_context is not None else None
        ),
        layout_context=(
            layout_context[0] if analyse and layout_context is not None else None
        ),
    )


def _with_localization(
    qualifiers: tuple[Qualifier, ...], context: DocContext
) -> tuple[Qualifier, ...]:
    """Les étiquettes d'une métrique de structure : celles de la projection, et ce que
    la localisation a écarté (``unlocalized_*``), triées."""
    if not isinstance(context.reference, CanonicalLayout) or not isinstance(
        context.hypothesis, CanonicalLayout
    ):
        return qualifiers
    lost = localization_qualifiers(context.reference, context.hypothesis)
    return tuple(sorted({*qualifiers, *lost}))


def _context_for(
    probe: ReferenceProbe,
    candidate: Artifact,
    signature: _Signature,
    *,
    partial: bool,
    inherited: bool,
    layout_text_level: ResolvedTextLevel,
) -> tuple[DocContext | None, Availability, tuple[Qualifier, ...]]:
    """Le contexte de la signature, l'axe « disponibilité » qui le dit, et les
    étiquettes des projections qui l'ont produit (référence et hypothèse)."""
    reference_type, hypothesis_type = signature
    if candidate.uri is None:
        return None, "output_missing", ()
    reference, raw_reference = probe.reference_and_raw(reference_type)
    if reference is None:
        return None, "gt_unreadable", ()
    try:
        raw, hypothesis_qualifiers = _project_side(
            candidate.uri,
            candidate.type,
            hypothesis_type,
            probe.view,
            probe.zones(reference_type),
        )
    except EvaluationError as exc:
        # Un artefact référencé mais absent du disque (ou illisible) n'abat que
        # son unité : le run, et les autres pipelines, sont notés (§ 2.1 b).
        logger.warning(
            "[scoring] sortie illisible (%s) : %s", probe.document.id, exc
        )
        found = Path(candidate.uri).is_file()
        return None, ("output_unreadable" if found else "output_missing"), ()
    if raw is None:
        return None, "output_unreadable", ()
    return (
        DocContext(
            document_id=probe.document.id,
            reference=reference,
            hypothesis=prepare(raw, probe.view),
            partial=partial,
            inherited=inherited,
            layout_text_level=layout_text_level,
            raw_reference=raw_reference if isinstance(raw_reference, str) else None,
            raw_hypothesis=raw if isinstance(raw, str) else None,
            probes=probe.probes() if isinstance(reference, str) else (),
            character_unit=probe.view.character_unit,
            raw_layouts=(raw_reference, raw)
            if isinstance(raw_reference, CanonicalLayout)
            and isinstance(raw, CanonicalLayout)
            else None,
        ),
        "available",
        tuple(
            sorted({*probe.qualifiers(reference_type), *hypothesis_qualifiers})
        ),
    )


#: Motifs d'échec qui disent « arrêtée » plutôt que « en panne » : le délai d'une
#: étape (``cancelled``) et l'annulation du run (``step_cancelled``).
_STOPPED = ("cancelled", "step_cancelled")


def view_outcome(
    unit: DocumentUsage | None, steps: Sequence[str], scored_step: str | None
) -> UnitOutcome:
    """L'issue de l'unité **pour l'étape que la vue note**.

    Lue sur les lignes d'étape de l'unité (``steps``, déclarées par l'étape et
    portées par son record), jamais déduite : ``failed`` si l'étape notée a échoué
    ou n'a pas été atteinte (une étape amont a échoué) ; sinon ``partial`` ou
    ``truncated`` si une étape jusqu'à celle qu'elle note (comprise) l'est — une
    correction aval coupée laisse la lecture amont complète (A2), une étape amont
    incomplète rend ce qui en dérive incomplet, et une étape à la fois incomplète
    et coupée est ``partial`` (la part manquante l'emporte sur l'axe 3). L'échec
    d'une étape **aval** ne change rien (F2).
    """
    if unit is None:
        return "ok"
    lines = {line.step_id: line for line in unit.steps}
    if scored_step is not None:
        line = lines.get(scored_step)
        if line is None:
            return "failed" if unit.outcome == "failed" else "ok"
        if line.outcome == "failed":
            return "failed"
    upstream = (
        steps[: steps.index(scored_step) + 1] if scored_step in steps else steps
    )
    issues = [
        issue for s in upstream if s in lines for issue in lines[s].step_issues
    ]
    if "partial" in issues:
        return "partial"
    return "truncated" if "truncated" in issues else "ok"


def layout_facts(
    unit: DocumentUsage | None, step: str | None
) -> tuple[bool, ResolvedTextLevel]:
    """``(inherited, layout_text_level)`` de l'étape notée, lus sur sa ligne ; sans
    ligne (appel direct) : ni filiation, et un niveau texte."""
    if unit is not None:
        for line in unit.steps:
            if line.step_id == step:
                return line.layout_inherited, line.layout_text_level
    return False, "present"


def lost_availability(
    unit: DocumentUsage | None, scored_step: str | None
) -> Availability | None:
    """Pourquoi l'étape notée n'a **rien produit**, ou ``None`` si elle a produit.

    ``step_failed`` / ``step_cancelled`` : son record est en échec (moteur,
    configuration ; délai ou annulation). ``step_not_reached`` : elle n'a pas de
    record parce qu'une étape **amont** a échoué — elle est réservée à l'aval d'un
    échec : une vue sans cible lit l'étape finale, qui est en échec ou en aval
    d'un échec.
    """
    if unit is None or unit.outcome != "failed":
        return None
    if scored_step is not None:
        line = next((x for x in unit.steps if x.step_id == scored_step), None)
        if line is None:
            return "step_not_reached"
        if line.outcome != "failed":
            return None
        return "step_cancelled" if line.reason in _STOPPED else "step_failed"
    return "step_cancelled" if unit.reason in _STOPPED else "step_failed"


def declares_view(view: EvaluationView, pipeline: PipelineSpec) -> bool:
    """La vue **voit** ce que ce pipeline produit : une étape (celle que
    ``target_step`` nomme, sinon l'une quelconque) **déclare** un type de sortie
    candidat de la vue. Lu sur la spec, jamais sur ce qu'une unité a produit :
    c'est ce qui fait de ``not_in_view`` une propriété du pipeline (D1)."""
    steps = (
        [step for step in pipeline.steps if step.id == view.target_step]
        if view.target_step is not None
        else list(pipeline.steps)
    )
    return any(
        output in view.candidate_types for step in steps for output in step.output_types
    )


def unusable_ground_truths(
    corpus: CorpusSpec, evaluation: EvaluationSpec, registry: MetricRegistry
) -> list[tuple[str, str]]:
    """``(document, uri)`` des vérités terrain que la vue lira et qui sont
    **absentes du disque ou illisibles** (octets non UTF-8, mise en page ou
    entités invalides) — à refuser **avant** le premier appel de moteur (F8,
    D9 ; § 2.1 e) : jamais exécuté et facturé sur tout le corpus pour
    s'effondrer à l'évaluation. La vérité terrain est donc **décodée** ici, une
    fois par fichier et par type. Seules celles que les métriques des vues
    liraient comptent ; un nom de métrique inconnu est refusé ailleurs."""
    unusable: dict[tuple[str, str], None] = {}
    checked: dict[tuple[str, ArtifactType], bool] = {}
    for view in evaluation.views:
        for name in view.metric_names:
            metric = registry.document_metric(name)
            if metric is None:
                continue
            for document in corpus.documents:
                resolved = _resolve_ground_truth(document, view, metric.input_types[0])
                if resolved is None:
                    continue
                uri, native = resolved[0].uri, resolved[1]
                if (uri, native) not in checked:
                    checked[(uri, native)] = _readable(uri, native)
                if not checked[(uri, native)]:
                    unusable[(document.id, uri)] = None
    return list(unusable)


def _readable(uri: str, native_type: ArtifactType) -> bool:
    if not Path(uri).is_file():
        return False
    try:
        load_representation(uri, native_type)
    except EvaluationError as exc:
        logger.warning("[scoring] vérité terrain illisible (%s) : %s", uri, exc)
        return False
    return True


def _resolve_ground_truth(
    document: DocumentRef, view: EvaluationView, reference_type: ArtifactType
) -> tuple[GroundTruthRef, ArtifactType] | None:
    """GT dont le type natif **alimente** ``reference_type`` (direct ou projeté)."""
    direct = document.gt_for(reference_type)
    if direct is not None:
        return direct, reference_type
    for gt in document.ground_truths:
        spec = view.projection_for(gt.type)
        if spec is not None and spec.target_type == reference_type:
            return gt, gt.type
    return None


def ground_truth_of(
    document: DocumentRef, view: EvaluationView, reference_type: ArtifactType
) -> GroundTruthRef | None:
    """La vérité terrain de ``document`` qui alimente ``reference_type`` sous
    ``view`` (directe ou projetée), ``None`` si aucune."""
    resolved = _resolve_ground_truth(document, view, reference_type)
    return None if resolved is None else resolved[0]


def _project_side(
    uri: str,
    native_type: ArtifactType,
    target_type: ArtifactType,
    view: EvaluationView,
    zones: ExclusionZones | None = None,
) -> tuple[object | None, tuple[Qualifier, ...]]:
    """Charge ``uri`` dans son type natif, projette vers ``target_type`` si besoin ;
    rend aussi les étiquettes de la projection (``order_by_id``). Les ``zones``
    exclues sortent d'une mise en page **avant** sa projection : projetée en texte,
    elle ne se situe plus (D-437, ``zone_reach``).

    Identité si types égaux ou tous deux *text-like* (même représentation ``str``).
    Sinon une ``ProjectionSpec`` de la vue doit pont(er) ``native → target`` ; à
    défaut, ``None`` (jonction non applicable, pas de comparaison factice).
    """
    representation = without_zones(load_representation(uri, native_type), zones)
    if native_type == target_type or (
        native_type in _TEXT_LIKE and target_type in _TEXT_LIKE
    ):
        return representation, ()
    spec = view.projection_for(native_type)
    if spec is None or spec.target_type != target_type:
        return None, ()
    projected = get_projector(spec.projector_name)(representation, spec.params)
    return projected, projection_qualifiers(spec.projector_name, representation)


__all__ = [
    "ReferenceProbe",
    "UnitScores",
    "declares_view",
    "metric_of",
    "score_unit",
    "unusable_ground_truths",
    "layout_facts",
    "lost_availability",
    "view_outcome",
]
