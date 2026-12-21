"""``RunResult`` — contrat de sortie **unique** d'un run (plein-scope, dégonflé).

Un seul format (pas de double représentation héritée). Dimensionné pour porter
toute métrique **scalaire** (texte/structure/NER/taxonomy…) et le détail
**par-document** dès sa conception, même quand seul un CER est écrit : ajouter
une métrique ou une vue est **additif**, jamais un changement d'enveloppe.
``schema_version`` couvre les évolutions structurelles ; les **clés** (``metric``,
``value``, ``support``, ``pipeline``, ``view``) sont un **contrat dur** avec le
rapport — renommer une clé est interdit (CLAUDE.md §12, déterminisme).

Contrat « analyses » (enveloppe, cf. D-066/D-067, E2) : les résultats
**non scalaires** (inférentiel, fronts de Pareto, paires de confusion, bins de
calibration…) passent par le canal unique ``RunResult.analyses`` — payloads
Pydantic figés (``evaluation.analysis``), **union discriminée par ``kind``**.
Règles dures : (1) les scalaires ``MetricScore`` restent la seule monnaie de
classement/historique ; (2) tout est calculé en ``evaluation/`` et écrit ici,
les rapports lisent sans recalculer ; (3) chaque payload naît **avec** son
calcul et son consommateur (même commit) — garde-fou « pas de consommateur =
supprimé ».
"""

from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cinoc.domain.evaluation import FailurePolicy
from cinoc.domain.identity import ObservationId
from cinoc.domain.layout import ResolvedTextLevel
from cinoc.domain.run import RunManifest
from cinoc.domain.usage import (
    FailureReason,
    LineOutcomes,
    ResourceUsage,
    StepIssue,
    UnitOutcome,
)
from cinoc.evaluation.analysis import Analysis
from cinoc.evaluation.statistics import ScalarReason, Statistic

#: Version du schéma. Une rupture **explicite** : un ``RunResult`` d'une autre
#: version est refusé à la lecture, jamais converti (CLAUDE.md §5.1).
SCHEMA_VERSION = 9

#: Ce qu'on dit à qui présente un JSON d'un autre schéma (ou sans version).
RENOTATION = (
    "Re-notez le run depuis son archive "
    "(cinoc run --resume-dir <archive> --offline)."
)


#: Axe 1 — la métrique s'applique-t-elle à ce document (§ 2.1 b) ? Les
#: « attendus » sont les observations ``applicable``. ``no_ground_truth`` : le
#: document n'a pas de vérité terrain de ce niveau ; ``not_transcribed`` : la
#: vérité terrain est vide parce que personne ne l'a saisie (déclaré par
#: l'importeur, P7 — ≠ une page blanche, applicable) ; ``not_in_view`` : la vue
#: ne voit pas ce que le pipeline produit (aucune étape ne rend un type
#: candidat de la vue) — une propriété du **pipeline** ; ``level_absent`` : la
#: métrique n'a pas de niveau à lire **pour ce document** (« niveau absent → non
#: applicable », ``CLAUDE.md`` §3) : vérité terrain ou sortie non localisée, niveau
#: texte absent, vérité terrain sans le niveau lu ; ``regions_inherited`` : les régions
#: de l'hypothèse viennent de la vérité terrain (filiation vérifiée de la chaîne,
#: § 2.4 d) — les mesurer contre elle ne mesure aucune segmentation ;
#: ``gt_refused`` : le fichier de zones exclues de la vérité terrain refuse la page
#: entière (QC segmentation, D-322) — elle n'est pas mesurée, pas notée zéro.
Applicability = Literal[
    "applicable",
    "no_ground_truth",
    "not_transcribed",
    "not_in_view",
    "level_absent",
    "regions_inherited",
    "gt_refused",
]

#: Étiquette d'une observation : ``order_by_id`` — la projection texte (de la
#: référence ou de l'hypothèse) a rangé par identifiant un membre sans géométrie
#: d'un groupe non ordonné (N7) ; la valeur dépend alors d'un ordre qui n'est
#: pas géométrique, et le dit. ``unlocalized_reference`` /
#: ``unlocalized_hypothesis`` : des régions de la vérité terrain (resp. de la sortie)
#: sans géométrie, d'aire nulle ou sur une page sans repère sont hors de la mesure de
#: structure (§ 2.4 d) ; la valeur ne les a pas vues, et le dit. ``frame_mismatch`` :
#: des pages de la référence et de la sortie aux proportions incohérentes (recadrage,
#: page tronquée) ont été mesurées dans un repère par axe qui les déforme (D-317).
Qualifier = Literal[
    "frame_mismatch",
    "order_by_id",
    "unlocalized_hypothesis",
    "unlocalized_reference",
]

#: Axe 2 — la sortie à noter existe-t-elle ? ``output_unreadable`` : une sortie
#: existe, mais ne se lit pas dans le type de la métrique (aucune projection) ;
#: ``gt_unreadable`` : de même pour la vérité terrain ; ``step_failed`` /
#: ``step_cancelled`` : l'étape que la vue note a échoué, ou a été arrêtée (délai,
#: annulation) — l'exécution est une cause, déclarée par l'exécuteur ;
#: ``step_not_reached`` : une étape **en amont** a échoué, celle-ci n'a jamais
#: été atteinte (aucun record). Une vue lit l'étape qu'elle note : l'échec d'une
#: étape aval ne touche pas la lecture de l'étape amont.
Availability = Literal[
    "available",
    "gt_unreadable",
    "output_missing",
    "output_unreadable",
    "step_failed",
    "step_cancelled",
    "step_not_reached",
]

#: Axe 3 — la sortie est-elle entière ? ``partial_output`` : l'étape l'a
#: **déclarée** incomplète (régions perdues, lignes en repli) ;
#: ``truncated_output`` : coupée par le fournisseur (``max_tokens``). Ni l'une
#: ni l'autre n'est notée par défaut (R6) : leur statistique est gardée à part
#: (``stat_partielle``), jamais jetée ni imputée en silence.
Validity = Literal["valid", "partial_output", "truncated_output"]


class MetricScore(BaseModel):
    """Valeur d'une métrique (agrégat ou par-document) et sa statistique.

    ``stat`` est la **statistique suffisante** de la famille de la métrique
    (``evaluation.statistics``) ; ``value`` en est la finalisation — celle du
    document, ou celle de la somme des statistiques pour l'agrégat (le micro,
    K1). ``value`` peut être ``None`` alors que ``stat`` existe : le scalaire
    est indéfini (``scalar_reason``, ex. ``zero_denominator`` pour une page à
    référence vide), mais la statistique contribue au micro. Sans ``stat``,
    rien n'a été mesuré. Par défaut, ``stat`` n'est présente que si les axes 1
    à 3 sont au vert ; la statistique d'une observation **partielle** ou
    **tronquée**, calculée sur ce qui a été produit, est gardée dans
    ``stat_partielle`` (§ 2.1 f) ; celle d'une unité **sans sortie exploitable**
    (échec, délai, sortie absente ou illisible), c'est-à-dire la statistique
    « sortie vide » qui entre dans la qualité opérationnelle, est dans
    ``stat_vide`` (D3).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    metric: str = Field(min_length=1, max_length=128)
    value: float | None = None
    stat: Statistic | None = None
    #: Pourquoi ``value`` est ``None`` alors que ``stat`` existe (axe 4).
    scalar_reason: ScalarReason | None = None
    #: **Exactitudes** : le taux d'erreur e/n **avant** le plancher max(0, ·)
    #: de ``value`` — publié à côté, avec les comptes de ``stat`` (B1).
    untruncated_error_rate: float | None = Field(default=None, ge=0)
    #: **Par document** : la statistique calculée sur ce qui a été produit quand
    #: la sortie est partielle ou tronquée (axe 3) — conservée, non notée par
    #: défaut. ``None`` pour une observation complète, ou sans aucune sortie.
    stat_partielle: Statistic | None = None
    #: **Par document** : la statistique « sortie vide » — celle de la référence
    #: face à une sortie vide du type noté —, présente pour toute unité attendue
    #: dont la sortie est inexploitable (échec, délai, sortie absente ou
    #: illisible). C'est ce qui entre dans la qualité **opérationnelle** à la
    #: place de la sortie (§ 2.1 c, D3) : l'archive porte tout ce qui permet de
    #: recalculer chaque agrégat. ``None`` pour une sortie lisible.
    stat_vide: Statistic | None = None
    #: **Par document** : les étiquettes de l'observation (triées, sans doublon,
    #: vides par défaut) ; rien sur un agrégat.
    qualifiers: tuple[Qualifier, ...] = ()
    #: **Par document** : l'identité de l'observation (K4, § 2.3 d) — ce qui a été
    #: noté (empreinte de la sortie), contre quoi (empreinte de la vérité terrain
    #: **de ce document**), sous quel protocole (``ProtocolDefinition``), vue et
    #: métrique. Corriger la vérité terrain d'un autre document ne la change pas ;
    #: une réévaluation sous une autre définition en produit de nouvelles. ``None``
    #: quand rien n'a été noté ni attendu, et sur un agrégat.
    observation_id: ObservationId | None = None
    #: **Agrégat** : le macro (moyenne **exacte** des scalaires sur D^M_P, par
    #: document ou par grappe selon la pondération du corpus), ``None`` si la
    #: métrique n'en a pas (dénominateur d'hypothèse) ou si D^M_P est vide ;
    #: ``macro_support`` = |D^M_P|.
    macro: float | None = None
    macro_support: int | None = Field(default=None, ge=0)
    #: **Agrégat** : ``{motif : nombre d'attendus non entrés}`` — le motif est la
    #: valeur de l'axe 2 ou 3 qui a écarté l'observation (``step_failed``,
    #: ``partial_output``…). ``{}`` : tous les attendus sont entrés. ``None``
    #: par document.
    coverage: dict[str, int] | None = None
    #: Axes de l'observation (**par document** ; ``None`` sur un agrégat).
    applicability: Applicability | None = None
    availability: Availability | None = None
    validity: Validity | None = None
    #: **Agrégat** : |D^μ_P|, le nombre d'observations dont la statistique
    #: entre dans **cet** agrégat (pages à référence vide comprises) ;
    #: **inter-moteurs** : observations du test. ``None`` par document (les
    #: dénominateurs sont dans ``stat``).
    support: int | None = Field(default=None, ge=0)
    #: **Agrégat seulement** — « n attendus » à côté de ``support`` (« n notés ») :
    #: les observations ``applicable`` (axe 1), qu'elles aient été notées ou non.
    #: Dans la qualité **conditionnelle**, l'écart entre les deux est ce que les
    #: axes 2 et 3 ont écarté (échecs, sorties partielles ou tronquées) ; ses
    #: motifs sont dans ``coverage``. Dans la qualité **opérationnelle**, les
    #: échecs sont notés comme une sortie vide et les partielles telles que
    #: produites : seul reste hors de ``support`` ce que rien ne permet de noter
    #: (vérité terrain illisible). ``expected`` et ``coverage`` sont les mêmes
    #: pour les deux. ``None`` par-document.
    expected: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _scalar_of_its_statistic(self) -> Self:
        if self.scalar_reason is not None and (
            self.stat is None or self.value is not None
        ):
            raise ValueError("un motif de scalaire indéfini va avec une statistique")
        if self.stat is not None and self.value is None and self.scalar_reason is None:
            raise ValueError("statistique sans scalaire : le motif est requis")
        if self.stat_partielle is not None and (
            self.validity not in ("partial_output", "truncated_output")
        ):
            raise ValueError("une statistique partielle va avec un axe 3 partiel")
        return self


class RunDocumentResult(BaseModel):
    """Scores d'un pipeline sur un document, sous une vue."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=256)
    pipeline: str = Field(min_length=1, max_length=128)
    view: str = Field(min_length=1, max_length=128)
    scores: tuple[MetricScore, ...] = Field(default_factory=tuple)
    #: Strate du document (genre/période…) si le corpus la porte, sinon ``None``.
    #: Projection de ``DocumentRef.metadata["stratum"]`` ; consommée par la
    #: composition / filtres / CER par strate (rendus seulement si présent).
    stratum: str | None = Field(default=None, max_length=128)
    #: Grappe du document (``DocumentRef.cluster``) ; ``None`` si le corpus n'en
    #: déclare pas — un document sans grappe forme la sienne (B3). Portée par
    #: chaque document pour que le macro par grappe se recalcule depuis le seul
    #: JSON (D4, invariant I).
    cluster: str | None = Field(default=None, max_length=256)
    #: **Référence** image du document (chemin corpus-relatif ou URL IIIF),
    #: jamais les octets → déterminisme/hash du résultat intacts. Résolue en
    #: vignette **au rendu** (adapter, hors résultat). ``None`` = pas d'image.
    image_ref: str | None = Field(default=None, max_length=2048)


#: Le statut de déclaration des classes de lignes d'un pipeline (§ 2.1 f) :
#: ``declared`` (chaque unité qui a produit une sortie déclare ses classes) ou
#: ``not_declared`` (une au moins ne déclare rien : aucun compte n'est publié).
LineOutcomesStatus = Literal["declared", "not_declared"]


class PipelineResult(BaseModel):
    """Agrégats d'un pipeline sous une vue : deux qualités, toujours publiées.

    - ``conditional_aggregate`` — observations **complètes** seules (axes 1 à 3
      au vert) : ce que le pipeline sait faire quand il va au bout ;
    - ``operational_aggregate`` — toutes les unités attendues : partielles et
      tronquées notées telles que produites, échecs notés comme une sortie
      vide : ce que l'utilisateur reçoit réellement.

    L'agrégat **principal** n'est pas stocké : ``principal_aggregate`` le dérive
    de la politique d'échec du run (``RunManifest.failure_policy`` : ``exclude``
    → conditionnelle, ``empty_page`` → opérationnelle). Les deux portent la même
    couverture (``expected``, ``coverage``) : ni l'une ni l'autre ne s'améliore
    sans que la couverture le dise. Population cible et pondération des grappes (B3) du
    corpus sont publiées avec elles ; ``line_outcomes`` somme les issues de
    lignes des unités (correction structurée, § 2.1 f), et
    ``line_outcomes_status`` dit si elles sont déclarées : ``declared`` (les comptes
    sont là, nuls si toutes les unités ont échoué : aucune ligne n'a été produite),
    ``not_declared`` (une unité qui a produit une sortie au moins ne déclare rien :
    aucun compte, jamais un zéro), ``None`` pour un pipeline sans étape qui déclare
    des classes de lignes.

    Un pipeline qui **ne voit pas** la vue (aucune étape ne déclare un type
    candidat) n'a pas d'entrée ici : il n'entre dans aucun agrégat de cette vue
    (D1).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    view: str = Field(min_length=1, max_length=128)
    conditional_aggregate: tuple[MetricScore, ...] = Field(default_factory=tuple)
    operational_aggregate: tuple[MetricScore, ...] = Field(default_factory=tuple)
    target_population: str | None = Field(default=None, max_length=512)
    cluster_weighting: Literal["document", "cluster"] = "document"
    line_outcomes: LineOutcomes | None = None
    line_outcomes_status: LineOutcomesStatus | None

    @model_validator(mode="after")
    def _counts_follow_the_status(self) -> Self:
        declared = self.line_outcomes_status == "declared"
        if (self.line_outcomes is not None) != declared:
            raise ValueError(
                "les comptes de lignes accompagnent le statut « declared », "
                "et lui seul."
            )
        return self

    def principal_aggregate(self, policy: FailurePolicy) -> tuple[MetricScore, ...]:
        """La qualité que ``policy`` désigne comme **principale** (Q9)."""
        if policy == "empty_page":
            return self.operational_aggregate
        return self.conditional_aggregate

    def other_aggregate(self, policy: FailurePolicy) -> tuple[MetricScore, ...]:
        """L'**autre** qualité que celle que ``policy`` désigne comme principale :
        un rapport qui écrit l'une écrit aussi l'autre, avec sa couverture (N9)."""
        if policy == "empty_page":
            return self.conditional_aggregate
        return self.operational_aggregate


class StepLine(BaseModel):
    """L'état d'**une étape** d'une unité, tel que son ``StepRecord`` le porte.

    ``outcome`` (``ok`` · ``truncated`` · ``partial`` · ``failed``) est l'issue de
    l'étape, ``reason`` et ``message`` disent pourquoi elle a échoué. ``usage`` est
    sa consommation (celle de l'étape fautive : ce qu'elle a fait facturer).
    ``served_models`` : les modèles que le fournisseur dit avoir servis ; ``()``
    pour un moteur local, ``None`` — « inconnu » — pour un modèle distant dont la
    réponse ne le dit pas. ``step_issues`` est l'ensemble **trié** des issues
    déclarées par l'étape (``partial`` · ``truncated``, les deux si elle est coupée
    et incomplète), ``line_outcomes`` les issues de lignes d'une correction
    structurée : l'évaluation les lit, ne les reconstruit jamais.

    ``produced_in`` : ``(run_id, repetition_id)`` du run qui a **produit** ce
    record ; ``reread`` : ce run-ci l'a **relu** de l'archive au lieu de
    l'exécuter. Une relecture ne change pas ``produced_in``. ``lookup_key`` : la clé
    du record de l'étape, qui permet de le retrouver dans un cache pour le sceller
    (``cinoc archive seal``) ; ``None`` pour une ligne construite sans record.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    step_id: str = Field(min_length=1, max_length=128)
    outcome: UnitOutcome
    reason: FailureReason | None = None
    message: str | None = Field(default=None, max_length=2000)
    usage: ResourceUsage
    served_models: tuple[str, ...] | None
    step_issues: tuple[StepIssue, ...] = ()
    line_outcomes: LineOutcomes | None = None
    reread: bool
    produced_in: tuple[str, int]
    lookup_key: str | None = None
    #: L'empreinte canonique du record que le run a produit ou relu (D2-bis) : ce que
    #: ``seal`` compare à celui du cache ; ``None`` pour une ligne sans record.
    record_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    #: La mise en page de cette étape **descend de la vérité terrain** du document
    #: (filiation vérifiée sur les records de sa chaîne, ``app.filiation``, § 2.4 d) :
    #: ses régions sont celles de la VT. L'évaluation le lit ; elle ne le déduit pas.
    layout_inherited: bool = False
    #: Le niveau texte **déclaré** de la mise en page de cette étape, ``inherited``
    #: résolu le long de la chaîne (``app.usage_lines``) : ``absent``, les métriques
    #: de texte par région ne lui sont pas applicables. Jamais lu sur le contenu.
    layout_text_level: ResolvedTextLevel = "present"

    @model_validator(mode="after")
    def _coherent(self) -> Self:
        if (self.outcome == "failed") != (self.reason is not None):
            raise ValueError(
                "un motif d'échec accompagne une issue « failed », et elle seule."
            )
        if list(self.step_issues) != sorted(set(self.step_issues)):
            raise ValueError("les issues d'une étape forment un ensemble trié.")
        return self


class HistoricalUsage(BaseModel):
    """Le coût de production des étapes **relues** d'une unité, produites par **un**
    run d'origine ``(run_id, repetition_id)`` : un coût historique, attribué à son
    run, qui n'a pas été engagé par celui qui le relit."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    produced_in: tuple[str, int]
    usage: ResourceUsage


class DocumentUsage(BaseModel):
    """Ligne d'exécution d'une unité (pipeline × document) : issue + ressources,
    et **le détail par étape** (``steps``).

    L'exécution a lieu une fois par (pipeline × document) — les vues sont des
    lentilles d'évaluation, sans coût d'exécution propre. Les durées sont du
    wall-clock (mesure d'environnement, comme les horodatages du manifeste).

    ``outcome`` (``ok`` · ``truncated`` · ``partial`` · ``failed``) est l'issue
    **déduite des records** de l'unité par l'exécution (``DocumentExecution``) et
    transportée telle quelle : une unité en échec a sa ligne, avec son motif codé
    (``reason``) et son message — c'est ce qui distingue un échec d'une absence.
    ``usage`` est ce que **ce run a engagé** : la somme de ses étapes **exécutées**,
    celle de l'étape fautive comprise (ce qu'une unité en échec a fait **facturer**
    avant d'échouer reste compté) ; un run qui ne fait que relire n'engage **rien**.
    ``historical_usage`` publie à part, **par run d'origine** (``produced_in``), le
    coût de production des étapes **relues** : deux grandeurs, jamais une somme (A12).
    ``partial`` : une étape a **déclaré** sa sortie incomplète (régions perdues,
    lignes de correction en repli) — l'évaluation lit cet état, ne le reconstruit
    jamais.

    ``steps`` (**obligatoire**) : une ligne par étape **enregistrée**, dans
    l'ordre. Une étape en aval d'un échec n'y figure pas (jamais atteinte). Il
    n'existe pas de ligne « sans étapes » : un JSON dont une ligne a perdu ses
    ``steps`` est refusé. ``step_issues`` et ``line_outcomes`` ne
    sont plus stockés ici : ce sont ceux des lignes d'étape, lus en une seule
    place.

    ``resumed`` : au moins une étape a été **relue de l'archive** (``--resume-dir``)
    et non exécutée par ce run — sa durée et ses jetons sont alors ceux de sa
    première exécution (D10, pilote D-281).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=256)
    pipeline: str = Field(min_length=1, max_length=128)
    usage: ResourceUsage
    historical_usage: tuple[HistoricalUsage, ...] = ()
    outcome: UnitOutcome = "ok"
    reason: FailureReason | None = None
    message: str | None = Field(default=None, max_length=2000)
    resumed: bool = False
    steps: tuple[StepLine, ...]

    @model_validator(mode="after")
    def _reason_iff_failed(self) -> Self:
        if (self.outcome == "failed") != (self.reason is not None):
            raise ValueError(
                "un motif d'échec accompagne une issue « failed », et elle seule."
            )
        return self

    @property
    def step_issues(self) -> dict[str, tuple[StepIssue, ...]]:
        """L'état déclaré **par étape** : l'ensemble trié des issues de chaque
        étape qui en déclare (vide pour une unité complète). Chaque vue lit celui
        de **son** étape et des étapes qui la précèdent (A2)."""
        return {
            line.step_id: line.step_issues for line in self.steps if line.step_issues
        }

    @property
    def line_outcomes(self) -> LineOutcomes | None:
        """Les issues de lignes déclarées par les étapes de correction structurée
        de l'unité, sommées ; ``None`` si aucune étape n'en déclare."""
        total: LineOutcomes | None = None
        for line in self.steps:
            if line.line_outcomes is not None:
                total = line.line_outcomes.merged_with(total)
        return total


class RunResult(BaseModel):
    """Sortie complète d'un run : manifeste + agrégats + détail par-document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    #: 9 (D-454) : l'analyse ``error_shares`` (la part de chaque type d'erreur dans
    #: le taux de chaque chaîne, rangée au run) entre dans l'union des analyses ;
    #: aucune valeur existante ne change, mais un v8 est refusé comme les autres.
    #: 7 (refonte des contrats, D-313). v6 (tranches 1a, 1b) : une observation
    #: porte la **statistique suffisante** de sa famille (``stat``) et non plus
    #: un ratio et un poids ; l'agrégat est la finalisation de la somme des
    #: statistiques (micro exact), un scalaire indéfini dit pourquoi
    #: (``scalar_reason``), une exactitude publie son taux d'erreur non tronqué,
    #: une observation ses axes. v7 (revue de 1a + 1b) : ``aggregate`` n'est plus
    #: stocké (``principal_aggregate`` le dérive de ``failure_policy``), chaque
    #: observation porte sa statistique « sortie vide » (``stat_vide``) et chaque
    #: document sa grappe (``cluster``) — tout agrégat se recalcule depuis le
    #: JSON —, ``step_issues`` est un ensemble trié d'issues par étape, un
    #: pipeline hors vue n'a pas d'entrée d'agrégat. Les valeurs de plusieurs
    #: métriques changent d'une version à l'autre : un JSON antérieur est
    #: **refusé** avec un message, jamais relu ni converti — on le re-note depuis
    #: son archive (``cinoc run --resume-dir … --offline``).
    #: Le **seul** point où la version s'écrit (``SCHEMA_VERSION``) ; le validateur
    #: ``_refuse_other_schemas`` refuse tout autre entier.
    schema_version: int = SCHEMA_VERSION
    manifest: RunManifest
    pipelines: tuple[PipelineResult, ...] = Field(default_factory=tuple)
    documents: tuple[RunDocumentResult, ...] = Field(default_factory=tuple)
    #: Une entrée par unité (pipeline × document) exécutée, **en échec compris**,
    #: triée (pipeline, document_id) — ordre déterministe. Vide pour un résultat
    #: reconstruit sans exécution (ex. chargement d'un JSON v1).
    usage: tuple[DocumentUsage, ...] = Field(default_factory=tuple)
    #: Canal des résultats **non scalaires** (contrat E2 ci-dessus) : payloads
    #: typés par famille, calculés par le runner, triés (view, kind, métrique)
    #: — ordre déterministe. Les rapports lisent, ne recalculent pas.
    analyses: tuple[Analysis, ...] = Field(default_factory=tuple)

    def principal_aggregate(self, entry: PipelineResult) -> tuple[MetricScore, ...]:
        """L'agrégat **principal** d'un pipeline, dérivé de la politique d'échec
        du run : ``exclude`` → la qualité conditionnelle, ``empty_page`` → la
        qualité opérationnelle. Jamais stocké une seconde fois (Q9)."""
        return entry.principal_aggregate(self.manifest.failure_policy)

    def other_aggregate(self, entry: PipelineResult) -> tuple[MetricScore, ...]:
        """L'autre qualité, dérivée de la même politique (N9)."""
        return entry.other_aggregate(self.manifest.failure_policy)

    @property
    def viewed_documents(self) -> tuple[RunDocumentResult, ...]:
        """Les entrées par document **vues** par leur vue.

        Un pipeline hors vue (aucune étape ne déclare un type candidat, D1) a
        toutes ses observations ``not_in_view`` : il n'a pas d'entrée d'agrégat
        dans cette vue, et pas de ligne dans ses tableaux par document
        (question 8). Ses entrées restent dans ``documents`` ; ses faits
        d'exécution restent dans ``usage``. Dérivé, jamais stocké."""
        return tuple(
            d
            for d in self.documents
            if not d.scores
            or any(s.applicability != "not_in_view" for s in d.scores)
        )

    @model_validator(mode="before")
    @classmethod
    def _refuse_other_schemas(cls, data: Any) -> Any:
        if isinstance(data, dict):
            version = data.get("schema_version", SCHEMA_VERSION)
            if isinstance(version, bool) or not isinstance(version, int):
                raise ValueError(
                    f"schema_version {version!r} n'est pas un entier : un "
                    f"RunResult porte l'entier {SCHEMA_VERSION}, ni une chaîne ni un "
                    f"flottant. {RENOTATION}"
                )
            if version != SCHEMA_VERSION:
                raise ValueError(
                    f"RunResult au schéma v{version}, attendu v{SCHEMA_VERSION} : "
                    "le sens ou la forme des agrégats a changé depuis — le "
                    f"fichier n'est ni relu ni converti. {RENOTATION}"
                )
        return data


__all__ = [
    "RENOTATION",
    "SCHEMA_VERSION",
    "Analysis",
    "Applicability",
    "Availability",
    "Validity",
    "DocumentUsage",
    "HistoricalUsage",
    "StepLine",
    "MetricScore",
    "LineOutcomesStatus",
    "PipelineResult",
    "RunDocumentResult",
    "RunResult",
]
