"""``evaluate_run`` — le runner (par-document → agrégat → inférence).

Reçoit des **artefacts déjà produits** (couche 4, via l'app) : il n'exécute aucun
moteur et n'importe pas ``pipeline``. **Trois passes** par vue : (1) par-document
— la **statistique suffisante** de chaque métrique, son scalaire et ses axes ;
(2) agrégat par pipeline — la finalisation de la **somme** des statistiques
(micro exact, K1), **support** exposé ; (3) **inférence** — les hypothèses
déclarées par la spec et les analyses de rangs, calculées sur les observations de
l'agrégat principal (``evaluation.inference``, ``evaluation.rank_analyses``). La
notation par document (statistique, scalaire, axes, normalisation de la vue)
vit dans ``evaluation.scoring`` ; les agrégats (deux qualités, couverture, macro)
et les supports apparié et global, dans ``evaluation.aggregation``.
"""

from __future__ import annotations

from collections.abc import Mapping

from cinoc.domain.artifacts import ArtifactType, StepArtifacts
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.evaluation import EvaluationSpec
from cinoc.domain.run import RunManifest
from cinoc.domain.usage import LineOutcomes
from cinoc.evaluation._view_collectors import COLLECTEURS, ViewCollectors
from cinoc.evaluation.aggregation import (
    ClusterKey,
    cluster_key,
    comparison_payload,
    complete_statistic,
    invention_payload,
    publish,
)
from cinoc.evaluation.calibration import calibration_analysis
from cinoc.evaluation.conformity import conformity_analysis
from cinoc.evaluation.context import ScoredSink, send_scored
from cinoc.evaluation.correction import correction_analysis
from cinoc.evaluation.decisions import decisions_analysis, declared_line_outcomes
from cinoc.evaluation.economics import economics_analysis
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.inference import (
    CorpusUnits,
    MetricSeries,
    paired_inference_analyses,
    plan_of,
)
from cinoc.evaluation.metric import DocumentMetric
from cinoc.evaluation.observation import ObservationIdentifier
from cinoc.evaluation.overlays import overlays_analysis
from cinoc.evaluation.protocol import ProtocolDefinition, ProtocolEnvironment
from cinoc.evaluation.rank_analyses import rank_analyses
from cinoc.evaluation.registry import MetricRegistry
from cinoc.evaluation.result import (
    Analysis,
    DocumentUsage,
    LineOutcomesStatus,
    MetricScore,
    PipelineResult,
    RunDocumentResult,
    RunResult,
)
from cinoc.evaluation.scoring import (
    ReferenceProbe,
    declares_view,
    layout_facts,
    lost_availability,
    metric_of,
    score_unit,
    view_outcome,
)
from cinoc.evaluation.statistics import Counts, reference_defines
from cinoc.evaluation.step_reading import (
    correction_readings,
    scored_artifact,
    scored_outputs,
    scored_step_id,
)
from cinoc.evaluation.triage import triage_analysis

#: { pipeline_name: { document_id: { step_id: { ArtifactType: Artifact } } } } —
#: les sorties de **chaque** étape (``by_step``), dans l'ordre d'exécution.
PipelineOutputs = Mapping[str, Mapping[str, StepArtifacts]]

#: { métrique : { pipeline : [score par doc, aligné] } }
_Series = dict[str, dict[str, list[MetricScore]]]

#: { métrique : { pipeline : [statistique opérationnelle par doc, alignée] } }
_Operational = dict[str, dict[str, list[Counts | None]]]

#: Les ``kind`` d'analyse que ce runner sait produire. Une spec qui en nomme un
#: autre est refusée **au chargement** plutôt que de rendre un résultat
#: silencieusement amputé — même contrat que ``metric_names`` face au registre.
ANALYSES_CONNUES: frozenset[str] = frozenset(COLLECTEURS.values()) | frozenset(
    {"calibration", "correction", "decisions", "economics", "hipe", "paired_inference"}
)


#: Contre une **référence OCR** (D-438) : montrer où deux lectures diffèrent. Le
#: reste dit « erreur », « invention » ou « amélioré », et demande une VT.
AGREEMENT_ANALYSES: frozenset[str] = frozenset({"document_texts", "document_lines"})

#: Valeur de spec réclamant le **mode détaillé** — toutes les analyses.
TOUTES_LES_ANALYSES = "toutes"


def _analyses_actives(evaluation: EvaluationSpec) -> frozenset[str] | None:
    """``None`` = l'ensemble demandé ; ``None`` retourné = toutes.

    Le **défaut est le mode rapide** : une spec qui ne dit rien ne paie que ses
    métriques. ``"toutes"`` réclame le mode détaillé, entier.
    """
    if evaluation.analyses == TOUTES_LES_ANALYSES:
        return None
    if evaluation.analyses is None:
        return frozenset()
    voulues = frozenset(evaluation.analyses)
    inconnues = sorted(voulues - ANALYSES_CONNUES)
    if inconnues:
        raise EvaluationError(
            "analyses inconnues : "
            + ", ".join(repr(k) for k in inconnues)
            + f" — connues : {', '.join(sorted(ANALYSES_CONNUES))}."
        )
    return voulues


def evaluate_run(
    *,
    corpus: CorpusSpec,
    evaluation: EvaluationSpec,
    pipeline_outputs: PipelineOutputs,
    registry: MetricRegistry,
    manifest: RunManifest,
    usage: tuple[DocumentUsage, ...] = (),
    scored_sink: ScoredSink | None = None,
) -> RunResult:
    """Calcule le ``RunResult`` depuis les sorties de pipelines et la GT.

    ``usage`` (ressources mesurées par l'orchestrateur, une entrée par
    pipeline × document exécuté) est embarqué tel quel, **trié** (pipeline,
    document_id) pour un ordre déterministe.

    ``scored_sink`` (optionnel) reçoit, pour chaque unité notée, la
    référence et la sortie **telles que les métriques texte les comparent**
    (normalisées par la vue, zones exclues retirées) : c'est par là que l'index
    des erreurs localise les éditions d'une statistique publiée, sans seconde
    normalisation qui pourrait diverger (D-406). Il ne change aucun résultat.
    """
    pipeline_order = [spec.name for spec in manifest.pipeline_specs]
    pipeline_specs = {spec.name: spec for spec in manifest.pipeline_specs}
    protocol = ProtocolDefinition.of(evaluation, registry, manifest.metadata)
    identifier = ObservationIdentifier(protocol.digest, registry)
    pipelines: list[PipelineResult] = []
    documents: list[RunDocumentResult] = []
    analyses: list[Analysis] = []
    #: Les observations de l'agrégat principal de chaque (vue × métrique) : ce que
    #: lit l'inférence appariée (déclarée par la spec) et les analyses de rangs.
    observed: list[MetricSeries] = []
    actives = _analyses_actives(evaluation)
    if evaluation.hypotheses is not None:
        evaluation.hypotheses.check_against(evaluation.views, set(pipeline_order))
    plan = plan_of(
        evaluation.hypotheses,
        exploratory=actives is None or "paired_inference" in actives,
    )
    empty_page = evaluation.failure_policy == "empty_page"
    #: L'état d'exécution **déclaré** de chaque unité (issue, motif, issues de
    #: lignes) : lu tel quel, jamais reconstruit d'après les textes (§ 2.1 f).
    units = {(u.pipeline, u.document_id): u for u in usage}
    document_ids = [document.id for document in corpus.documents]
    #: Grappe de chaque document (un document sans grappe est la sienne, B3).
    clusters = [
        cluster_key(document.cluster, document.id) for document in corpus.documents
    ]
    units_of_inference = CorpusUnits(
        document_ids,
        clusters,
        corpus.cluster_weighting,
        any(document.cluster is not None for document in corpus.documents),
    )
    for view in evaluation.views:
        series: _Series = {name: {} for name in view.metric_names}
        operational: _Operational = {name: {} for name in view.metric_names}
        agreement = view.against_ocr_reference
        wanted = actives
        if agreement:
            wanted = AGREEMENT_ANALYSES & (
                AGREEMENT_ANALYSES if actives is None else actives
            )
        collectors = ViewCollectors(view, wanted)
        #: La **famille** de la vue : les pipelines dont une étape déclare un type
        #: candidat. Un pipeline hors vue n'entre dans aucun agrégat, support,
        #: tri ni test de cette vue, et ses échecs ne changent le support de
        #: personne (D1).
        family = [
            name for name in pipeline_order if declares_view(view, pipeline_specs[name])
        ]
        # La référence de chaque document, lue **une fois** pour tous les pipelines.
        probes = {
            document.id: ReferenceProbe(view, document, registry)
            for document in corpus.documents
        }
        #: L'étape que la vue note, pour chaque pipeline : lue sur la **spec**
        #: (``target_step``, sinon l'étape la plus aval qui déclare un type
        #: candidat), jamais sur ce qu'une unité a produit — c'est ce qui permet
        #: de dire qu'elle a échoué, ou qu'elle n'a pas été atteinte.
        if any(
            metric_of(registry, name).input_types[0] == ArtifactType.ENTITIES
            for name in view.metric_names
        ):
            for probe in probes.values():
                collectors.observe_reference(probe.reference(ArtifactType.ENTITIES))
        scored_ids = {
            name: scored_step_id(view, pipeline_specs[name]) for name in pipeline_order
        }
        for pipeline_name in pipeline_order:
            for name in view.metric_names:
                series[name][pipeline_name] = []
                operational[name][pipeline_name] = []
            by_document = pipeline_outputs.get(pipeline_name, {})
            step_id = scored_ids[pipeline_name]
            step_ids = [step.id for step in pipeline_specs[pipeline_name].steps]
            for document in corpus.documents:
                by_step = by_document.get(document.id, {})
                candidate = scored_artifact(
                    view, pipeline_name, by_step.get(step_id or "", {})
                )
                unit = units.get((pipeline_name, document.id))
                scored = score_unit(
                    view,
                    probes[document.id],
                    candidate,
                    pipeline_name in family,
                    view_outcome(unit, step_ids, step_id),
                    lost_availability(unit, step_id),
                    registry,
                    empty_page,
                    *layout_facts(unit, step_id),
                )
                identified = identifier.identify(
                    scored.scores, view, document, candidate
                )
                collectors.observe(
                    pipeline_name,
                    document.id,
                    identified,
                    scored.text_context,
                    scored.entity_context,
                    scored.layout_context,
                )
                if scored_sink is not None:
                    send_scored(
                        scored_sink,
                        (view.name, pipeline_name, document.id),
                        scored.text_context,
                        scored.layout_context,
                    )
                for name, score, stat in zip(
                    view.metric_names, identified, scored.operational, strict=True
                ):
                    series[name][pipeline_name].append(score)
                    operational[name][pipeline_name].append(stat)
                documents.append(
                    RunDocumentResult(
                        document_id=document.id,
                        pipeline=pipeline_name,
                        view=view.name,
                        scores=identified,
                        stratum=document.metadata.get("stratum"),
                        cluster=document.cluster,
                        image_ref=document.image_uri,
                    )
                )
            if pipeline_name in family:
                pipelines.append(
                    _pipeline_result(
                        pipeline_name,
                        view.name,
                        [metric_of(registry, name) for name in view.metric_names],
                        series,
                        operational,
                        clusters,
                        corpus,
                        *declared_line_outcomes(pipeline_specs[pipeline_name], units),
                    )
                )
        metric_series = _metric_series(
            view.name,
            [metric_of(registry, name) for name in view.metric_names],
            family,
            series,
            operational,
            empty_page,
        )
        if not agreement:  # un écart plus petit ne prouve rien : aucun test
            observed.extend(metric_series)
        analyses.extend(
            _support_analyses(
                view.name,
                metric_series,
                series,
                operational,
                document_ids,
                clusters,
                corpus.cluster_weighting,
                probes,
                agreement,
            )
        )
        analyses.extend(
            collectors.build(
                view.name,
                document_ids,
                series.get("cer", {}),
            )
        )
        # Analyses **autonomes** (≠ collecteurs) : elles lisent corpus /
        # pipeline_outputs / usage directement, hors du cycle observe→build.
        calibration = None
        if wanted is None or "calibration" in wanted:
            # Les confiances de l'étape **notée** (D-285, D9) : celles d'un OCR
            # ne disent rien du texte qu'un LLM a corrigé derrière lui.
            calibration = calibration_analysis(
                view, corpus, scored_outputs(scored_ids, pipeline_outputs)
            )
        if calibration is not None:
            analyses.append(calibration)
        if "cer" in view.metric_names and (wanted is None or "economics" in wanted):
            economics = economics_analysis(
                view.name, "cer", series["cer"], usage, manifest, scored=scored_ids
            )
            if economics is not None:
                analyses.append(economics)
        correction = None
        if wanted is None or "correction" in wanted:
            correction = correction_analysis(
                view,
                corpus,
                correction_readings(
                    view, scored_ids, pipeline_specs, pipeline_outputs
                ),
            )
        if correction is not None:
            analyses.append(correction)
        # Ce qu'un correcteur a **refusé** de changer : invisible dans le texte
        # de sortie, donc invisible partout ailleurs.
        decisions = None
        if wanted is None or "decisions" in wanted:
            undeclared = frozenset(
                name
                for name in pipeline_order
                if declared_line_outcomes(pipeline_specs[name], units)[1] != "declared"
            )
            decisions = decisions_analysis(
                view.name,
                {
                    pipeline: {
                        document: by_step.get(scored_ids[pipeline] or "", {})
                        for document, by_step in by_document.items()
                    }
                    for pipeline, by_document in pipeline_outputs.items()
                },
                undeclared,
            )
        if decisions is not None:
            analyses.append(decisions)

    # Inférence appariée des hypothèses **déclarées** (Holm par famille) et, sur
    # demande, des comparaisons hors famille (exploratoires) ; analyses de rangs
    # **toujours** calculées (coût négligeable) — chacune a son payload.
    analyses.extend(paired_inference_analyses(observed, units_of_inference, plan))
    analyses.extend(rank_analyses(observed, units_of_inference, plan))

    # Post-passe cross-vues : la conformité HIPE lit les résultats des vues
    # raw/hipe/heritage déjà calculés (zéro re-scoring) — cf. ``conformity``.
    conformity = (
        conformity_analysis(
            evaluation.views, pipelines, documents, evaluation.failure_policy
        )
        if actives is None or "hipe" in actives
        else None
    )
    if conformity is not None:
        analyses.append(conformity)
    # Le tri des pages du contrôle de segmentation (D-327) : calculé dès que la
    # spec **déclare** sa règle — il n'y a pas de seuil implicite.
    if evaluation.triage is not None:
        triage = triage_analysis(evaluation.triage, documents)
        analyses.append(triage)
        overlays = overlays_analysis(
            triage,
            next(v for v in evaluation.views if v.name == evaluation.triage.view),
            corpus, pipeline_specs, pipeline_outputs,
        )  # fmt: skip
        if overlays is not None:
            analyses.append(overlays)

    # Protocole, et environnement **à la fin** : ses extensions ont noté.
    published = {
        "protocol": protocol.model_dump(mode="json"),
        "protocol_environment": ProtocolEnvironment.current().model_dump(mode="json"),
    }
    return RunResult(
        manifest=manifest.model_copy(update=published),
        pipelines=tuple(pipelines),
        documents=tuple(documents),
        usage=tuple(sorted(usage, key=lambda u: (u.pipeline, u.document_id))),
        analyses=tuple(
            sorted(
                analyses,
                key=lambda a: (
                    a.view,
                    a.payload.kind,
                    getattr(a.payload, "metric", ""),
                ),
            )
        ),
    )


def _pipeline_result(
    pipeline: str,
    view: str,
    metrics: list[DocumentMetric],
    series: _Series,
    operational: _Operational,
    clusters: list[ClusterKey],
    corpus: CorpusSpec,
    line_outcomes: LineOutcomes | None,
    line_status: LineOutcomesStatus | None,
) -> PipelineResult:
    """Les agrégats d'un pipeline : les deux qualités.

    **Conditionnelle** : la finalisation de la **somme** des statistiques des
    observations complètes (le micro, K1 : Σ erreurs / Σ longueurs de référence
    pour un taux d'erreur, F1(Σtp, Σfp, Σfn) pour un F1, max(0, 1 − Σe/Σn) pour
    une exactitude — plancher au corpus, B1) ; une page à référence vide y entre
    par sa statistique. **Opérationnelle** : ce que l'utilisateur reçoit — les
    partielles et tronquées telles que produites, les échecs comme une sortie
    vide. Les deux portent la **même** couverture (« n notés / n attendus » et
    ses motifs). ``failure_policy`` choisit la principale, que
    ``RunResult.principal_aggregate`` dérive : ``exclude`` → conditionnelle,
    ``empty_page`` → opérationnelle (§ 2.1 e, f) ; elle n'est pas stockée.
    """
    conditional: list[MetricScore] = []
    operational_scores: list[MetricScore] = []
    for metric in metrics:
        scores = series[metric.name][pipeline]
        conditional.append(
            publish(
                metric,
                [
                    (index, stat)
                    for index, score in enumerate(scores)
                    if (stat := complete_statistic(score)) is not None
                ],
                scores,
                clusters,
                corpus.cluster_weighting,
            )
        )
        operational_scores.append(
            publish(
                metric,
                [
                    (index, stat)
                    for index, stat in enumerate(operational[metric.name][pipeline])
                    if stat is not None
                ],
                scores,
                clusters,
                corpus.cluster_weighting,
            )
        )
    return PipelineResult(
        pipeline=pipeline,
        view=view,
        conditional_aggregate=tuple(conditional),
        operational_aggregate=tuple(operational_scores),
        target_population=corpus.target_population,
        cluster_weighting=corpus.cluster_weighting,
        line_outcomes=line_outcomes,
        line_outcomes_status=line_status,
    )


def _metric_series(
    view: str,
    metrics: list[DocumentMetric],
    family: list[str],
    series: _Series,
    operational: _Operational,
    empty_page: bool,
) -> list[MetricSeries]:
    """Les observations de l'agrégat **principal** de chaque métrique de la vue.

    Seuls les pipelines de la **famille** de la vue y entrent (un pipeline hors
    vue n'est comparable à personne et ne change le support de personne), et,
    parmi eux, ceux que la métrique lit. Les observations sont celles de
    l'agrégat principal : complètes sous ``exclude``, opérationnelles sous
    ``empty_page`` — le Δ, le tri et le test qui l'accompagne ont ainsi le même
    support (§ 2.1 c, A4, A6 ; D10).
    """
    out: list[MetricSeries] = []
    for metric in metrics:
        viewed = [
            pipeline
            for pipeline in family
            if any(
                score.applicability != "not_in_view"
                for score in series[metric.name][pipeline]
            )
        ]
        out.append(
            MetricSeries(
                view,
                metric,
                tuple(viewed),
                {
                    pipeline: (
                        list(operational[metric.name][pipeline])
                        if empty_page
                        else [
                            complete_statistic(score)
                            for score in series[metric.name][pipeline]
                        ]
                    )
                    for pipeline in viewed
                },
            )
        )
    return out


def _support_analyses(
    view: str,
    observed: list[MetricSeries],
    series: _Series,
    operational: _Operational,
    document_ids: list[str],
    clusters: list[ClusterKey],
    weighting: str,
    probes: Mapping[str, ReferenceProbe],
    agreement: bool,
) -> list[Analysis]:
    """Supports apparié et global, et invention hors référence, par métrique
    (aucune p : ce sont des supports, pas de l'inférence)."""
    out: list[Analysis] = []
    for item in observed:
        metric, viewed, stats = item.metric, list(item.pipelines), item.stats
        if len(viewed) < 2:
            continue
        comparison = comparison_payload(
            metric, viewed, stats, document_ids, clusters, weighting
        )
        if comparison is not None:
            out.append(Analysis(scope="corpus", view=view, payload=comparison))
        applicable = {
            pipeline: [
                s.applicability == "applicable" for s in series[metric.name][pipeline]
            ]
            for pipeline in viewed
        }
        without = [
            _without_reference(
                metric,
                probes[document_id],
                [operational[metric.name][p][index] for p in viewed],
                any(applicable[p][index] for p in viewed),
            )
            for index, document_id in enumerate(document_ids)
        ]
        invention = invention_payload(
            metric, viewed, stats, document_ids, without, applicable
        )
        if invention is not None and not agreement:
            out.append(Analysis(scope="corpus", view=view, payload=invention))
    return out


def _without_reference(
    metric: DocumentMetric,
    probe: ReferenceProbe,
    stats: list[Counts | None],
    applicable: bool,
) -> bool:
    """La **référence** du document ne définit pas le scalaire de la métrique.

    Lu sur la statistique d'un pipeline qui en a une (elle porte n_réf, ou
    tp + fn), sinon sur la référence face à une sortie vide : jamais sur le
    scalaire d'un pipeline (R5)."""
    if not applicable:
        return False
    found = next((stat for stat in stats if stat is not None), None)
    if found is None:
        found = probe.empty_statistic(metric)
    return found is not None and not reference_defines(found)


__all__ = ["PipelineOutputs", "evaluate_run"]
