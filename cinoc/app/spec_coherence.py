"""Cohérence d'une spec **avant** de l'exécuter (couche 6).

Une spec peut être *valide* — types compatibles, briques connues — et pourtant
décrire un montage qui ne fera pas ce qu'on croit. Ce module vérifie ce qui ne
se lit que sur **plusieurs étapes à la fois**, et qu'aucune brique isolée ne
peut donc contrôler.

Le cas qui l'a motivé, mesuré sur la campagne BNL : une table
``psm_by_class="plain text:6,title:6"`` posée sur un reconnaisseur par région,
alors que le segmenteur en amont posait d'autres étiquettes. **Rien ne
matchait**, chaque région retombait sur le réglage par défaut, et le run
s'exécutait sans un mot — le défaut n'apparaissait que dans un CER légèrement
dégradé, indiscernable d'un moteur médiocre.

Placé en ``app`` et non dans l'exécuteur : c'est une règle de **planification**,
elle doit valoir pour la CLI (``cinoc run --check``) comme pour le lanceur web,
sans que la couche 4 ait à connaître le paramètre d'un adapter particulier.
"""

from __future__ import annotations

from collections.abc import Mapping

from cinoc.app.error_shares import requested as error_shares_requested
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.errors import CinocError
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.errors import EvaluationError
from cinoc.evaluation.metrics.rewrite import occurrences
from cinoc.evaluation.producer import producer_matches
from cinoc.evaluation.registry import MetricRegistry, register_default_metrics
from cinoc.evaluation.representations import view_profile
from cinoc.evaluation.scoring import ReferenceProbe
from cinoc.evaluation.sign_inventory import SPACE_BEFORE
from cinoc.formats.text.conventions import check_declared_forms
from cinoc.pipeline.protocols import ParamValue


class SpecCoherenceError(CinocError):
    """La spec décrit un montage qui ne ferait pas ce qu'il annonce."""


def _source_layout(pipeline: PipelineSpec, step: PipelineStep) -> PipelineStep | None:
    """L'étape qui fournit le ``LAYOUT`` d'une étape par région."""
    from cinoc.domain.artifacts import ArtifactType  # noqa: PLC0415

    origine = (step.inputs_from or {}).get(ArtifactType.LAYOUT)
    if origine is None:
        return None
    return pipeline.step_by_id(str(origine))


def check_region_class_settings(spec: RunSpec) -> None:
    """Une table « classe → réglage » doit parler la langue de son segmenteur.

    Refuse une intersection **vide** entre les classes réglées et celles que le
    segmenteur amont sait poser. Une intersection partielle passe : régler deux
    classes sur dix est un choix légitime ; n'en régler aucune ne l'est pas,
    c'est une table écrite pour un autre modèle.
    """
    from cinoc.adapters.ocr.tesseract import parse_psm_by_class  # noqa: PLC0415

    for pipeline in spec.pipelines:
        for step in pipeline.steps:
            if not step.fanout:
                continue
            table = str(
                (spec.adapter_kwargs.get(step.adapter_name) or {}).get(
                    "psm_by_class", ""
                )
            )
            if not table:
                continue
            reglees = set(parse_psm_by_class(table))
            source = _source_layout(pipeline, step)
            if source is None:
                continue
            connues = declared_labels(
                source.adapter_name,
                spec.adapter_kwargs.get(source.adapter_name) or {},
            )
            if connues is None:
                continue
            if not connues:
                raise SpecCoherenceError(
                    f"étape {step.id!r} : une table 'psm_by_class' est posée, "
                    f"mais le segmenteur {source.adapter_name!r} ne pose aucune "
                    "classe sémantique — il n'y a rien à régler par classe."
                )
            if not reglees & connues:
                raise SpecCoherenceError(
                    f"étape {step.id!r} : 'psm_by_class' règle "
                    f"{sorted(reglees)}, mais le segmenteur "
                    f"{source.adapter_name!r} pose {sorted(connues)}. Aucune "
                    "classe en commun : la table serait ignorée en silence et "
                    "chaque région retomberait sur le réglage par défaut."
                )


def declared_labels(
    kind: str, kwargs: Mapping[str, ParamValue]
) -> frozenset[str] | None:
    """Vocabulaire d'étiquettes d'une brique, ``None`` si elle n'en déclare pas.

    Lu sur la **classe**, pas sur l'instance : un vocabulaire est une propriété
    du modèle, pas de son réglage, et le lire sans construire évite de charger
    des poids pour valider une spec.
    """
    from cinoc.app.modules.registry import (  # noqa: PLC0415
        ModuleRegistry,
        register_default_modules,
    )

    registre = ModuleRegistry()
    register_default_modules(registre)
    try:
        module = registre.build(kind, kwargs)
    except CinocError:
        return None
    labels = getattr(type(module), "LABELS", None)
    return frozenset(labels) if labels is not None else None


def check_transcription(spec: RunSpec) -> None:
    """La déclaration ``transcription`` du corpus : chaque convention nommée existe
    dans ``conventions.yaml``, la forme est l'une des siennes, et
    ``no_space_before`` ne cite que des signes que l'inventaire sait suivre."""
    declared = spec.corpus.transcription
    if declared is None:
        return
    try:
        check_declared_forms(declared.conventions)
    except CinocError as exc:
        raise SpecCoherenceError(f"corpus : transcription : {exc}") from exc
    unknown = sorted(set(declared.no_space_before) - set(SPACE_BEFORE))
    if unknown:
        raise SpecCoherenceError(
            f"corpus : transcription : 'no_space_before' cite {unknown} ; signes "
            f"admis : {SPACE_BEFORE}."
        )


def check_view_profiles(spec: RunSpec) -> None:
    """Un profil défini par une vue (``custom_profile``) se construit, ne prend pas
    le nom d'un profil intégré, et deux vues qui le nomment le définissent pareil
    (le protocole l'enregistre sous son nom)."""
    seen: dict[str, object] = {}
    for view in spec.evaluation.views:
        if view.custom_profile is None:
            continue
        try:
            view_profile(view)
        except EvaluationError as exc:
            raise SpecCoherenceError(f"vue {view.name!r} : {exc}") from exc
        name = str(view.normalization_profile)
        if seen.setdefault(name, view.custom_profile) != view.custom_profile:
            raise SpecCoherenceError(
                f"vue {view.name!r} : le profil {name!r} est défini autrement par "
                "une autre vue ; un nom ne désigne qu'une définition."
            )


def check_probes(spec: RunSpec) -> None:
    """Les sondes de fidélité (D-452) : dans chaque vue qui note ``rewrite_rate``, la
    forme de chaque sonde — **normalisée par le profil de la vue**, comme la
    métrique la cherche — figure dans la vérité terrain **normalisée** du document.
    Une sonde absente de la vérité terrain (coquille de la déclaration, ou forme que
    le profil replie en autre chose) est refusée, document et sonde nommés."""
    views = [v for v in spec.evaluation.views if "rewrite_rate" in v.metric_names]
    documents = [d for d in spec.corpus.documents if d.probes]
    if not views or not documents:
        return
    registry = MetricRegistry()
    register_default_metrics(registry)
    for view in views:
        for document in documents:
            scored = ReferenceProbe(view, document, registry)
            reference = scored.reference(ArtifactType.RAW_TEXT)
            if not isinstance(reference, str):
                raise SpecCoherenceError(
                    f"document {document.id!r} : des sondes de fidélité sont "
                    f"déclarées, mais la vue {view.name!r} n'y lit aucune vérité "
                    "terrain texte."
                )
            for raw, probe in zip(document.probes, scored.probes(), strict=True):
                if not occurrences(reference, probe.form):
                    raise SpecCoherenceError(
                        f"document {document.id!r} : la sonde {raw.form!r} "
                        f"({raw.kind}) ne figure pas dans sa vérité terrain "
                        f"(vue {view.name!r}, texte normalisé par son profil)."
                    )


def check_risk_profile(spec: RunSpec) -> None:
    """Le profil de risque (K5b, D-454) lit les parts d'erreurs : il exige qu'elles
    soient demandées (``analyses: [error_shares]`` ou ``toutes``), et sa chaîne de
    référence est l'une des chaînes du run. Une déclaration sans effet est refusée,
    non ignorée en silence."""
    declared = spec.evaluation.risk_profile
    if declared is None:
        return
    if not error_shares_requested(spec):
        raise SpecCoherenceError(
            "evaluation : risk_profile lit l'analyse 'error_shares' : demandez-la "
            "(analyses: [error_shares], ou analyses: toutes)."
        )
    names = [p.name for p in spec.pipelines]
    reference = declared.reference_pipeline
    if reference is not None and reference not in names:
        raise SpecCoherenceError(
            f"evaluation : risk_profile : la chaîne de référence {reference!r} "
            f"n'est pas une chaîne du run "
            f"(chaînes : {names})."
        )


def producer_notes(spec: RunSpec) -> tuple[str, ...]:
    """Les pipelines qui emploient le producteur de la vérité terrain : un
    avertissement, jamais un refus (``PLAN_CONVENTIONS`` § 1.4). Même règle que le
    rapport (``evaluation.producer``)."""
    transcription = spec.corpus.transcription
    if transcription is None or transcription.producer is None:
        return ()
    name = transcription.producer.name
    return tuple(
        f"le pipeline {m.pipeline!r} emploie {m.found_in!r}, qui correspond au "
        f"producteur déclaré de la vérité terrain ({name!r}, reconnu par "
        f"{m.declared!r}) : avantagé par construction, à ne pas classer contre "
        "les autres sans le dire."
        for m in producer_matches(transcription, spec.pipelines, spec.adapter_kwargs)
    )


def check(spec: RunSpec) -> None:
    """Tous les contrôles de cohérence. Lève au **premier** manquement."""
    # Importé ici : ``alto_corpus`` tire le dépôt de corpus, qui n'a rien à faire
    # dans le chargement de ce module (et le cycle serait réel).
    from cinoc.app.alto_corpus import refuse_self_reference  # noqa: PLC0415
    from cinoc.app.ladder import check_ladders  # noqa: PLC0415

    check_transcription(spec)
    check_view_profiles(spec)
    check_ladders(spec)
    check_probes(spec)
    check_risk_profile(spec)
    check_region_class_settings(spec)
    # Un ALTO lu contre la vérité extraite de lui-même : zéro par construction,
    # pour une spec écrite à la main comme pour une recette (D-307).
    refuse_self_reference(spec)


def independence_note(spec: RunSpec) -> str | None:
    """Sans grappe déclarée, l'hypothèse que feront les tests : des documents
    indépendants. Cinoc ne crée jamais de grappe ; il la dit avant le run, pour
    que 100 pages de deux journaux ne passent pas pour 100 preuves (D-315)."""
    documents = spec.corpus.documents
    if len(documents) < 2 or any(doc.cluster for doc in documents):
        return None
    return (
        "le document, supposé indépendant des autres (aucune grappe déclarée). "
        "Des documents d'une même source (journal, fascicule, manuscrit) ? "
        "Déclarez-la dans `cluster`, sinon les p sont optimistes."
    )


def views_without_truth(spec: RunSpec) -> tuple[str, ...]:
    """Les vues qu'aucun document ne peut mesurer, faute de vérité terrain du type
    qu'attendent leurs métriques (directe ou projetée). Un avertissement, pas un
    refus : un run peut servir à produire des sorties ; mais une vue qui ne
    mesurera rien doit se lire avant le run, pas dans un rapport vide (D-404, F7).
    """
    from cinoc.app.metric_registry import metric_registry_for  # noqa: PLC0415
    from cinoc.evaluation.scoring import ground_truth_of, metric_of  # noqa: PLC0415

    registry = metric_registry_for(spec)
    notes: list[str] = []
    for view in spec.evaluation.views:
        references = {
            metric_of(registry, name).input_types[0] for name in view.metric_names
        }
        if not references:
            continue
        if not any(
            ground_truth_of(document, view, reference) is not None
            for document in spec.corpus.documents
            for reference in references
        ):
            notes.append(
                f"vue {view.name!r} : aucun document n'a de vérité terrain pour "
                "elle — elle ne mesurera rien."
            )
    return tuple(notes)


__all__ = [
    "SpecCoherenceError",
    "check",
    "check_probes",
    "check_region_class_settings",
    "check_transcription",
    "check_view_profiles",
    "declared_labels",
    "independence_note",
    "producer_notes",
    "views_without_truth",
]
