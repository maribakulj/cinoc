"""``MetricSpec``, ``EvaluationView``, ``EvaluationSpec``.

Comparer des pipelines hétérogènes en projetant leurs sorties vers une
vue d'évaluation explicite. On ne compare jamais directement un OCR brut
et une sortie ALTO reconstruite : on compare leur projection dans une vue
commune, et le rapport explicite ce que la vue ignore.

- ``MetricSpec`` — déclare une métrique (nom + signature de types +
  catégorie + unité). **Purement déclaratif** : pas de callable.
  L'association nom → fonction se fait dans le registre runtime (couche
  evaluation), pas ici.
- ``EvaluationView`` — déclare une vue (candidats + projection + métriques
  + dimensions ignorées).
- ``EvaluationSpec`` — container de N vues.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    field_serializer,
    field_validator,
    model_serializer,
    model_validator,
)

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.errors import CinocError
from cinoc.domain.frozen import frozen_mapping
from cinoc.domain.projection import ProjectionSpec

#: Profil de normalisation d'une vue qui n'en nomme aucun (D-271, D-285) :
#: NFC, invisibles retirés, **tout blanc** — saut de ligne compris — réduit à une
#: espace. Le nom vit ici parce que le champ en a besoin ; le profil lui-même
#: est une donnée de la couche ``formats`` (``NORMALIZATION_PROFILES``), qui
#: vérifie qu'il existe. La comparaison **brute** se demande explicitement :
#: ``normalization_profile: null``.
DEFAULT_NORMALIZATION_PROFILE = "flat_text"


class MetricCategory(StrEnum):
    """Validité qu'une métrique peut revendiquer (D-289).

    - ``ESTABLISHED`` — conforme à une référence **nommée** (outil ou
      publication), dont un oracle vérifie le calcul quand il est exécutable ;
    - ``ADAPTED`` — variante justifiée d'une référence nommée (repli,
      tolérance, appariement propre) : la variante est dite à la fiche ;
    - ``EXPLORATORY`` — construction de Cinoc sans référence nommée.

    Seules les établies entrent au classement et aux tests de significativité ;
    une exploratoire n'est pas fausse, elle n'a pas encore la validité qu'un
    classement lui prêterait.
    """

    ESTABLISHED = "established"
    ADAPTED = "adapted"
    EXPLORATORY = "exploratory"


class MetricUnit(StrEnum):
    """Ce que dénombre la **statistique** d'une métrique — le dénominateur de
    son agrégat micro (D-016, D-313) : un CER compte des caractères de
    référence, un WER des mots, un F1 d'entités des entités. C'est l'unité que
    la fiche du glossaire doit nommer."""

    CHARACTER = "character"
    WORD = "word"
    CHARACTER_TRIGRAM = "character_trigram"
    LINE = "line"
    REGION = "region"
    ENTITY = "entity"
    NUMERIC_SEQUENCE = "numeric_sequence"
    PROBE = "probe"


class MetricSpec(BaseModel):
    """Description déclarative d'une métrique enregistrable.

    Attributs
    ---------
    name:
        Identifiant unique dans un registre.
    input_types:
        Tuple ``(reference_type, hypothesis_type)`` ; le registre
        sélectionne les métriques applicables à une jonction par cette
        signature.
    higher_is_better:
        ``True`` pour les métriques de qualité (F1, recall), ``False``
        pour les métriques d'erreur (CER, WER).
    tags:
        Étiquettes libres pour grouper (``"text"``, ``"structure"``…).
    category:
        :class:`MetricCategory` — **requise** : une métrique sans catégorie
        n'est pas enregistrable (D-289).
    unit:
        :class:`MetricUnit` — **requise** : ce que compte la statistique.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    input_types: tuple[ArtifactType, ArtifactType]
    description: str = ""
    higher_is_better: bool = False
    tags: frozenset[str] = Field(default_factory=frozenset)
    category: MetricCategory
    unit: MetricUnit

    @field_serializer("tags", when_used="json")
    def _tags_sorted(self, value: frozenset[str]) -> list[str]:
        # Un ``frozenset`` de chaînes s'itère selon le hachage, randomisé d'un
        # processus à l'autre : trié, le JSON est le même à chaque run (§12).
        return sorted(value)


class LadderRung(BaseModel):
    """Ce qui fait d'une vue **un échelon** de l'échelle de taux d'une autre
    (D-451) : le nom de la vue de départ et les conventions repliées **en plus**
    de son profil, cumulées (le premier échelon en replie une, le dernier toutes
    celles de l'échelle)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    base: str = Field(min_length=1, max_length=128)
    conventions: tuple[str, ...] = Field(min_length=1)


#: L'unité du « caractère » des métriques qui comptent des caractères : le point de
#: code (défaut, Python) ou le graphème (cluster étendu d'UAX #29, comme OCR-D et
#: dinglehopper). Choisie par la vue, donc écrite au protocole (D-453).
CharacterUnit = Literal["codepoint", "grapheme"]


class EvaluationView(BaseModel):
    """Une vue d'évaluation = une lentille pour comparer des pipelines.

    Répond à : « lequel des pipelines produit la meilleure sortie sous cet
    angle ? » Un pipeline ne produisant aucun artefact dans
    ``candidate_types`` est omis explicitement (pas de score factice).

    ``projection`` s'applique à tous les candidats ;
    ``projections_by_source_type`` permet une projection conditionnelle
    par type source. ``normalization_profile`` nomme le profil appliqué des
    deux côtés : omis, c'est :data:`DEFAULT_NORMALIZATION_PROFILE` (NFC,
    invisibles retirés, blancs écrasés) ; ``None`` **explicite** demande la
    comparaison brute (aucune normalisation). Le nom est toujours écrit dans
    le ``RunResult`` : un lecteur sait quelle convention a produit le chiffre.
    ``custom_profile`` : la **définition en données** d'un profil propre à la vue
    (champs de ``NormalizationProfile`` + ``conventions``, liste d'identifiants de
    ``conventions.yaml``) ; ``normalization_profile`` en est alors le nom, qui ne
    peut pas être celui d'un profil intégré. Son contenu entre dans le protocole,
    comme celui d'un profil intégré. Validé au chargement de la spec
    (``app.spec_coherence``), absent du JSON quand il vaut ``None``.
    ``ladder`` : l'**échelle de taux** de la vue (D-451), une liste ordonnée
    d'identifiants de ``conventions.yaml``. ``None`` (défaut) : l'échelle que le
    corpus déclare (``transcription.conventions``), pour la première vue texte ;
    ``()`` : aucune. ``app.ladder`` en tire **une vue par échelon** (``rung``) :
    la vue elle-même, plus les conventions 1..k, sous un profil défini en données.
    Un échelon est une vue ordinaire pour le moteur, qui ne note que ses taux.
    Absents du JSON quand ils valent ``None``.
    ``character_unit`` : l'unité du caractère de ``cer``, ``cer_diplo`` et
    ``char_accuracy`` (et des confusions de caractères) : ``grapheme`` (défaut
    depuis D-455 : une lettre et ses marques combinantes comptent pour un) ou
    ``codepoint``. **Toujours écrite** dans le JSON : un fichier sans ce champ
    est antérieur à D-455 (schéma ≤ 8, refusé) et ne se lit plus au nouveau
    défaut. Elle entre dans le protocole avec la vue. Les autres analyses et
    métriques au caractère restent en points de code (D-453).
    ``char_exclude`` filtre des caractères APRÈS
    ``normalization_profile``. ``ignored_dimensions`` est affiché pour
    signaler ce que la comparaison ne dit pas.

    ``target_step`` nomme l'**étape** dont la sortie est notée. ``None``
    (défaut) : l'étape la plus aval qui produit un type candidat — la règle
    d'avant, devenue explicite. Nommer une étape intermédiaire note un préfixe
    du pipeline **dans le même run**, sans le réexécuter (ablation : OCR seul /
    OCR + correction). Une étape inconnue d'un pipeline du run est refusée au
    chargement de la spec (``RunSpec``). Absente du JSON quand elle vaut
    ``None`` : le résultat d'une spec sans cible reste celui d'avant.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    description: str = ""
    candidate_types: frozenset[ArtifactType] = Field(...)
    projection: ProjectionSpec | None = None
    projections_by_source_type: dict[ArtifactType, ProjectionSpec] = Field(
        default_factory=dict,
    )
    normalization_profile: str | None = Field(
        default=DEFAULT_NORMALIZATION_PROFILE, max_length=128
    )
    custom_profile: Annotated[dict[str, Any], AfterValidator(frozen_mapping)] | None = (
        None
    )
    char_exclude: str | None = Field(default=None, max_length=512)
    character_unit: CharacterUnit = "grapheme"
    metric_names: tuple[str, ...] = Field(default_factory=tuple)
    ignored_dimensions: tuple[str, ...] = Field(default_factory=tuple)
    warnings: tuple[str, ...] = Field(default_factory=tuple)
    target_step: str | None = Field(default=None, min_length=1, max_length=128)
    ladder: tuple[str, ...] | None = None
    rung: LadderRung | None = None

    @field_validator("candidate_types")
    @classmethod
    def _native_response_is_never_scored(
        cls, value: frozenset[ArtifactType]
    ) -> frozenset[ArtifactType]:
        """``NATIVE_JSON`` n'est pas une transcription : il n'est jamais candidat.

        C'est la réponse brute d'une API, dont le texte noté n'est qu'une
        lecture ; la noter comparerait du JSON à une vérité terrain. Le refus
        vaut au chargement, avant qu'une vue vide ne coûte un run.
        """
        if ArtifactType.NATIVE_JSON in value:
            raise CinocError(
                "'candidate_types' ne peut pas contenir 'native_json' : la réponse "
                "native d'un moteur n'est pas une sortie à noter (c'est sa "
                "lecture en texte qui l'est)."
            )
        return value

    @field_serializer("candidate_types", when_used="json")
    def _candidates_sorted(
        self, value: frozenset[ArtifactType]
    ) -> list[ArtifactType]:
        """Triés par valeur : l'ordre d'un ``frozenset`` suit le hachage des
        chaînes, randomisé par processus — deux runs de la même spec sortaient
        ``[raw_text, corrected_text]`` puis l'inverse (invariant §12)."""
        return sorted(value, key=lambda t: t.value)

    @model_serializer(mode="wrap")
    def _omit_default_target(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.target_step is None:
            data.pop("target_step", None)
        if self.custom_profile is None:
            data.pop("custom_profile", None)
        if self.ladder is None:
            data.pop("ladder", None)
        if self.rung is None:
            data.pop("rung", None)
        return data

    def accepts(self, artifact_type: ArtifactType) -> bool:
        """Vrai si cette vue peut consommer un artefact du type donné."""
        return artifact_type in self.candidate_types

    def projection_for(
        self, source_type: ArtifactType,
    ) -> ProjectionSpec | None:
        """Projection à appliquer pour un artefact source donné.

        1. ``projections_by_source_type[source_type]`` si présent ;
        2. ``projection`` si son ``source_type`` matche ;
        3. ``None`` (artefact comparé tel quel).
        """
        if source_type in self.projections_by_source_type:
            return self.projections_by_source_type[source_type]
        if (
            self.projection is not None
            and self.projection.source_type == source_type
        ):
            return self.projection
        return None


#: Ce que devient une unité en échec dans les agrégats (cf. ``EvaluationSpec``).
FailurePolicy = Literal["exclude", "empty_page"]

#: Les deux qualités d'un agrégat (§ 2.1 c) : ``conditional`` (observations
#: complètes) et ``operational`` (ce que l'utilisateur reçoit).
PrincipalQuality = Literal["conditional", "operational"]


class FailurePolicyError(CinocError):
    """Une politique d'échec hors ``FailurePolicy`` (ni ``exclude`` ni
    ``empty_page``) : elle ne désigne aucune qualité principale, et n'est jamais
    lue comme une autre."""


_PRINCIPAL_QUALITY: dict[str, PrincipalQuality] = {
    "exclude": "conditional",
    "empty_page": "operational",
}


def principal_quality(policy: FailurePolicy) -> PrincipalQuality:
    """Le nom de la qualité que ``policy`` désigne comme **principale** :
    ``exclude`` → ``conditional``, ``empty_page`` → ``operational``. La seule
    table de cette correspondance : l'agrégat principal, l'historique (qui la
    lit pour refuser une ligne incohérente) et le CSV la lisent ici ; elle vit en
    ``domain`` parce que l'historique (couche 5) ne peut pas lire ``evaluation``.
    Une politique hors ``FailurePolicy`` lève ``FailurePolicyError``."""
    try:
        return _PRINCIPAL_QUALITY[policy]
    except KeyError:
        raise FailurePolicyError(
            f"politique d'échec {policy!r} inconnue : attendue ``exclude`` ou "
            "``empty_page``"
        ) from None


#: Les deux estimandes de l'inférence appariée (``CONTRATS.md`` § 2.1 d) : le Δ
#: **micro** (Σ(e_A − e_B) / Σ n : ratio de sommes) et le Δ **macro** (moyenne
#: des différences de scalaires sur D^M_AB).
InferenceEstimand = Literal["micro", "macro"]


class Hypothesis(BaseModel):
    """Une hypothèse **déclarée** : (vue, métrique, estimande, paire de pipelines).

    Le premier pipeline de la paire est A : Δ = A − B. La déclaration est faite
    **avant l'expérience** (B4) : elle fixe la famille que Holm corrige et sa
    taille m, indépendamment des résultats.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    view: str = Field(min_length=1, max_length=128)
    metric: str = Field(min_length=1, max_length=128)
    estimand: InferenceEstimand
    pair: tuple[str, str]

    @field_validator("pair")
    @classmethod
    def _two_distinct_pipelines(cls, value: tuple[str, str]) -> tuple[str, str]:
        a, b = value
        if not a or not b or len(a) > 128 or len(b) > 128:
            raise ValueError("une paire nomme deux pipelines (1 à 128 caractères)")
        if a == b:
            raise ValueError(f"une paire compare deux pipelines distincts, pas {a!r}")
        return value

    @property
    def comparison(self) -> tuple[str, str, str, frozenset[str]]:
        """Ce que l'hypothèse compare, sans l'orientation de la paire : deux
        hypothèses de même ``comparison`` sont le même test (Δ et −Δ)."""
        return (self.view, self.metric, self.estimand, frozenset(self.pair))


class InferenceFamilies(BaseModel):
    """Les familles **déclarées** de la spec : principale et secondaire.

    Holm s'applique à chacune des deux, au niveau α (Q1) ; sans déclaration
    aucune inférence confirmatoire n'est publiée (B4). ``seed`` est la graine
    des tirages de SF et des permutations de rangs au-delà de 2^16 (A10).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    primary: tuple[Hypothesis, ...] = ()
    secondary: tuple[Hypothesis, ...] = ()
    seed: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _no_repeated_comparison(self) -> InferenceFamilies:
        """Une comparaison n'est déclarée qu'**une** fois : la répéter (ou
        l'inverser) gonflerait m sans un test de plus."""
        seen: set[tuple[str, str, str, frozenset[str]]] = set()
        for hypothesis in (*self.primary, *self.secondary):
            if hypothesis.comparison in seen:
                a, b = hypothesis.pair
                raise ValueError(
                    f"hypothèse déclarée deux fois : ({hypothesis.view!r}, "
                    f"{hypothesis.metric!r}, {hypothesis.estimand!r}, "
                    f"({a!r}, {b!r}))"
                )
            seen.add(hypothesis.comparison)
        return self

    def check_against(
        self, views: Sequence[EvaluationView], pipelines: Collection[str]
    ) -> None:
        """Refuse une hypothèse qui nomme une vue, une métrique de cette vue ou un
        pipeline que le run ne porte pas — au chargement, pas après un run payé."""
        metrics = {view.name: view.metric_names for view in views}
        for hypothesis in (*self.primary, *self.secondary):
            if hypothesis.view not in metrics:
                raise CinocError(
                    f"hypothèse sur la vue {hypothesis.view!r} : la spec ne "
                    f"déclare que {sorted(metrics)}."
                )
            if hypothesis.metric not in metrics[hypothesis.view]:
                raise CinocError(
                    f"hypothèse sur la métrique {hypothesis.metric!r} : la vue "
                    f"{hypothesis.view!r} ne calcule que "
                    f"{list(metrics[hypothesis.view])}."
                )
            unknown = [name for name in hypothesis.pair if name not in pipelines]
            if unknown:
                raise CinocError(
                    f"hypothèse sur le pipeline {unknown[0]!r} : le run ne porte "
                    f"que {sorted(pipelines)}."
                )


class TriageRule(BaseModel):
    """La règle qui étiquette chaque page ``keep`` / ``resegment`` /
    ``undetermined`` (QC segmentation Q8, D-327), **déclarée**, jamais implicite.

    Le coût de la segmentation d'une page est ``metric(kept) − metric(ideal)`` (en
    fraction : 0,02 = 2 points de CER), sur les mêmes caractères de la vérité
    terrain ; ``resegmented``, s'il est nommé, donne aussi le gain
    ``metric(kept) − metric(resegmented)``. Une page est ``keep`` quand la borne
    haute de son coût, au niveau ``confidence``, ne dépasse pas ``threshold`` ;
    ``resegment`` quand la borne basse le dépasse ; ``undetermined`` sinon.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    #: La vue qui note les pipelines, et une métrique à statistique d'éditions
    #: (``reference_region_cer`` dans la vue ``structure`` pour la campagne).
    view: str = Field(min_length=1, max_length=128)
    metric: str = Field(min_length=1, max_length=128)
    #: Pipeline à segmentation gardée (GG), pipeline à segmentation idéale (VV),
    #: et, facultatif, pipeline resegmenté (NN).
    kept: str = Field(min_length=1, max_length=128)
    ideal: str = Field(min_length=1, max_length=128)
    resegmented: str | None = Field(default=None, min_length=1, max_length=128)
    threshold: float = Field(ge=0, le=1)
    confidence: float = Field(gt=0.5, lt=1)

    @model_validator(mode="after")
    def _distinct_pipelines(self) -> TriageRule:
        named = [self.kept, self.ideal]
        if self.resegmented:
            named.append(self.resegmented)
        if len(set(named)) != len(named):
            raise ValueError("règle de tri : trois pipelines distincts attendus.")
        return self


#: Part de la référence en dessous de laquelle une sortie est tenue pour tronquée
#: (profil de risque, K5b) : moins de la moitié des caractères de la vérité terrain.
#: Un choix, déclaré au résultat : une sortie plus courte que la moitié de sa
#: référence n'est plus une transcription abîmée, c'est une page dont il manque une
#: partie.
DEFAULT_TRUNCATION_THRESHOLD = 0.5


class RiskProfileSpec(BaseModel):
    """Ce que le profil de risque d'un run lit, **déclaré** (K5b, D-454).

    ``reference_pipeline`` : la chaîne à côté de laquelle on lit les autres (un OCR
    classique, par exemple) ; elle doit être l'une des chaînes du run.
    ``truncation_threshold`` : une sortie de moins de cette part des caractères de
    la référence est comptée tronquée. Ni l'un ni l'autre ne change une métrique :
    ils règlent la lecture des parts d'erreurs (analyse ``error_shares``), dont
    cette déclaration exige qu'elle soit demandée.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    reference_pipeline: str | None = Field(default=None, min_length=1, max_length=128)
    truncation_threshold: float = Field(
        default=DEFAULT_TRUNCATION_THRESHOLD, gt=0, lt=1
    )


class EvaluationSpec(BaseModel):
    """Container de N ``EvaluationView`` qu'un benchmark applique.

    ``analyses`` déclare les **analyses** voulues, par leur ``kind`` — un
    registre les résout, comme ``metric_names`` pour les métriques.

    ===================  ==========================================
    valeur               effet
    ===================  ==========================================
    ``None`` (défaut)    **mode rapide** : les métriques déclarées,
                         les analyses de rangs (``rank_analyses``) et
                         l'inférence des hypothèses **déclarées**
                         (``hypotheses``), rien d'autre
    ``"toutes"``         mode détaillé : toutes les analyses, et les
                         lignes **exploratoires** hors famille
    ``("diagnostics",)`` seulement celles nommées
    ``()``               aucune (identique au défaut, explicite)
    ===================  ==========================================

    **Pourquoi le défaut est le mode rapide.** Une spec qui déclare six
    métriques faisait produire **trente-quatre analyses**, et celles-ci
    pesaient 98,6 % du temps : 13 secondes de métriques contre 15 minutes
    d'analyses, sur trente unités déjà exécutées. Produire par défaut ce que
    personne n'a demandé, puis offrir le moyen de l'éteindre, est l'ordre
    inverse du bon.

    ``hypotheses`` déclare, **avant l'expérience**, les comparaisons dont on
    veut une inférence confirmatoire : une famille principale et une famille
    secondaire, chacune corrigée par Holm (``CONTRATS.md`` § 2.1 d, B4, Q1).
    Sans déclaration, aucune p corrigée n'est publiée : une famille exhaustive
    par défaut (720 tests sur ``dresden.yaml``) ne laisserait plus rien de
    rejetable. Toute autre comparaison est un Δ ponctuel, ou — sur demande
    (``analyses``) — une ligne exploratoire à p non corrigée.

    ``failure_policy`` dit ce que devient une unité **en échec** (aucune sortie)
    dans les agrégats. ``"exclude"`` (défaut) : elle sort de la moyenne, et
    chaque agrégat porte « n notés / n attendus » pour le montrer.
    ``"empty_page"`` (sensibilité) : elle est notée **comme une page vide** —
    la statistique de sa référence face à une sortie vide, sous ce nom (un CER
    de 1, une exactitude de 0, un taux d'insertion de 0 : toute la référence
    est en suppressions). Elle remplace ``max_error``, retiré avec la
    statistique suffisante (D-313) : « la pire valeur de l'échelle » selon le
    signe de la métrique n'est la statistique d'aucune sortie. Ni l'une ni
    l'autre ne touche aux cas « vérité terrain absente » ou « métrique
    inapplicable », qui restent non notés.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    views: tuple[EvaluationView, ...] = Field(default_factory=tuple)
    analyses: tuple[str, ...] | Literal["toutes"] | None = None
    failure_policy: FailurePolicy = "exclude"
    hypotheses: InferenceFamilies | None = None
    #: Règle de tri des pages du contrôle de segmentation (QC Q8, D-327). Absente :
    #: aucun tri — il n'y a **pas** de seuil par défaut (plan § 8.3). Omise de la
    #: sérialisation quand elle l'est : l'identité des specs existantes ne change pas.
    triage: TriageRule | None = None
    #: Réglages du profil de risque (K5b, D-454). Omis de la sérialisation quand ils
    #: sont absents, comme ``triage``.
    risk_profile: RiskProfileSpec | None = None

    @model_serializer(mode="wrap")
    def _omit_absent_options(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for name in ("triage", "risk_profile"):
            if getattr(self, name) is None:
                data.pop(name, None)
        return data


__all__ = [
    "DEFAULT_NORMALIZATION_PROFILE",
    "DEFAULT_TRUNCATION_THRESHOLD",
    "EvaluationSpec",
    "EvaluationView",
    "FailurePolicy",
    "FailurePolicyError",
    "Hypothesis",
    "InferenceEstimand",
    "InferenceFamilies",
    "LadderRung",
    "MetricCategory",
    "MetricSpec",
    "MetricUnit",
    "PrincipalQuality",
    "RiskProfileSpec",
    "TriageRule",
    "principal_quality",
]
