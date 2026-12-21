"""Canal « analyses » du ``RunResult`` — résultats **non scalaires** (couche 3).

Contrat E2 (D-066, D-067) : les scalaires ``MetricScore`` restent la
seule monnaie de classement/historique ; ``analyses`` porte le **contexte
structuré** (inférentiel, diagnostics…), calculé dans ``evaluation/`` et
seulement **lu** par les rapports. Chaque famille ajoute son payload Pydantic
figé ici, discriminé par ``kind``, dans le même commit que son calcul et son
consommateur (garde-fou « pas de consommateur = supprimé »).

Familles : ``paired_inference`` et ``rank_analyses`` (inférence conditionnelle,
``evaluation.inference_payloads``), ``economics`` (coûts, débit, Pareto),
``diagnostics`` (confusions, pires lignes, documents difficiles), ``calibration``
(ECE/MCE), ``taxonomy`` (classes d'erreurs par règles pures — quelles erreurs, pas
seulement combien).
"""

from __future__ import annotations

from fractions import Fraction
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from cinoc.evaluation.comparison import ComparisonPayload, InventionPayload
from cinoc.evaluation.inference_payloads import (
    PairedInferencePayload,
    RankAnalysesPayload,
)
from cinoc.evaluation.qc_payloads import (
    LayoutViewsPayload,
    RegionAttributionPayload,
    RegionTypesPayload,
    SegmentationOverlaysPayload,
    SegmentationTriagePayload,
)


class HistoricalEconomics(BaseModel):
    """Le coût de production, par **un** run d'origine, des étapes qu'un run a
    **relues** : un coût historique, attribué à son run (``produced_in`` =
    ``(run_id, répétition)``), que le run qui relit n'a pas engagé. Jamais ajouté
    aux grandeurs engagées de la ligne qui le porte : une campagne qui veut un total
    compte chaque run d'origine une fois."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    produced_in: tuple[str, int]
    #: Unités dont une étape du préfixe vient de ce run d'origine.
    n_documents: int = Field(ge=0)
    duration_seconds: float | None = Field(default=None, ge=0)
    tokens_in: int | None = Field(default=None, ge=0)
    tokens_out: int | None = Field(default=None, ge=0)
    billed_pages: int | None = Field(default=None, ge=0)
    cost_eur: float | None = Field(default=None, ge=0)
    basis: str = Field(min_length=1, max_length=256)


class PipelineEconomics(BaseModel):
    """Ressources et coût estimé d'un pipeline sur le run (par vue : CER joint).

    Les durées, jetons, pages et coûts sont ceux que **ce run a engagés** (les
    étapes qu'il a exécutées) ; le coût de production des étapes qu'il a relues est
    publié à part, par run d'origine (``historical``) — jamais sommé aux premiers.

    ``cost_eur`` est **indicatif** : temps machine (durée mesurée × taux
    horaire) + jetons cloud au tarif de la table ; ``None`` si un étage cloud
    a un modèle absent de la table (jamais un zéro silencieux — ``basis`` le
    dit). Tous les nombres sont des fonctions auditables des mesures E1.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    n_documents: int = Field(ge=0)
    duration_seconds: float | None = Field(default=None, ge=0)
    tokens_in: int | None = Field(default=None, ge=0)
    tokens_out: int | None = Field(default=None, ge=0)
    #: Parties des jetons ci-dessus (``ResourceUsage``) : entrée lue / écrite
    #: en cache, sortie de raisonnement — ``None`` si aucune unité ne les rend.
    #: Le raisonnement est **dans** ``tokens_out`` : affiché, jamais recompté.
    tokens_cache_read: int | None = Field(default=None, ge=0)
    tokens_cache_write: int | None = Field(default=None, ge=0)
    tokens_reasoning: int | None = Field(default=None, ge=0)
    #: Modèles (``kind/modèle``) dont des jetons de cache rendus n'ont **pas**
    #: de tarif dans la table (lecture sans ``cache_read_eur_per_mtok``, ou
    #: toute écriture) : ``cost_eur`` est ``None`` plutôt qu'un tarif plein ou
    #: un oubli ; le rapport le dit (« jetons de cache non tarifés »).
    unpriced_cache: tuple[str, ...] = ()
    #: Pages facturées à la page, **tentatives facturables comprises** (une
    #: par requête d'image : fan-out, tentative coupée après envoi), unités en
    #: échec comprises ; ``None`` sans étage facturé à la page.
    billed_pages: int | None = Field(default=None, ge=0)
    #: Unités **relues de l'archive** : leurs étapes relues n'engagent rien dans ce
    #: run (voir ``historical``).
    n_resumed: int = Field(default=0, ge=0)
    #: Modèles (``kind/modèle``) servis par un serveur **auto-hébergé** déclaré
    #: (``self_hosted``) : aucun tarif de fournisseur ne leur est appliqué, leur
    #: coût est le temps machine ; leurs jetons restent mesurés et affichés.
    self_hosted: tuple[str, ...] = ()
    cost_eur: float | None = Field(default=None, ge=0)
    #: Le coût de production des étapes **relues**, par run d'origine (trié) : une
    #: autre grandeur que ``cost_eur``, jamais additionnée à elle.
    historical: tuple[HistoricalEconomics, ...] = ()
    #: « machine » · « machine+jetons » · « tarif inconnu : <kind:model> » (un
    #: endpoint hors de la table : « <kind/model> @ <hôte:port> ») ·
    #: « jetons de cache non tarifés : <kind/model> » ;
    #: suivi de « — tarif de l'alias demandé : <kind/alias> pour <servi> » quand
    #: un instantané daté absent de la table prend le tarif de son alias.
    basis: str = Field(min_length=1, max_length=256)
    cer: float | None = None
    #: Erreurs estimées sur la vue : Σ (S + D + I) des statistiques du CER.
    estimated_errors: float | None = Field(default=None, ge=0)
    pages_per_hour: float | None = Field(default=None, ge=0)
    #: Débit **simulé** : retire un temps de relecture supposé par erreur
    #: résiduelle (``time_per_error_seconds``) — une hypothèse, pas une mesure.
    pages_per_hour_effective: float | None = Field(default=None, ge=0)


class MarginalCost(BaseModel):
    """Coût marginal d'un pipeline vs le moins cher : € par erreur évitée."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    baseline: str = Field(min_length=1, max_length=128)
    cost_delta_eur: float
    errors_avoided: float
    #: ``None`` si le surcoût n'évite aucune erreur (dominé).
    eur_per_avoided_error: float | None = Field(default=None, ge=0)


class EconomicsPayload(BaseModel):
    """Économie d'un run sous une vue : coûts, débits, fronts de Pareto.

    La péremption de la table de tarifs est évaluée contre ``completed_at``
    du manifeste (déterministe — pas d'horloge au rendu).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["economics"] = "economics"
    #: Axe qualité des fronts de Pareto (la métrique phare de la vue).
    metric: str = Field(min_length=1, max_length=128)
    currency: str = Field(min_length=1, max_length=8)
    hourly_rate_eur: float = Field(ge=0)
    time_per_error_seconds: float = Field(ge=0)
    pricing_valid_until: str = Field(min_length=1, max_length=32)
    pricing_stale: bool
    pipelines: tuple[PipelineEconomics, ...] = ()
    #: Non-dominés sur (métrique, coût) puis (métrique, durée) — tri stable.
    pareto_cost: tuple[str, ...] = ()
    pareto_speed: tuple[str, ...] = ()
    marginal: tuple[MarginalCost, ...] = ()
    #: Non-``None`` : les comparaisons de coût entre pipelines (Pareto, coût
    #: marginal) ne sont **pas calculées** — ce run a relu des étapes, dont le coût
    #: de production est réparti sur plusieurs runs (``PipelineEconomics.historical``).
    #: Jamais calculées sur le seul engagé : un pipeline relu paraîtrait gratuit.
    not_computed: str | None = Field(default=None, max_length=256)


class CharConfusion(BaseModel):
    """Substitution récurrente : caractère attendu → caractère produit."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    expected: str = Field(min_length=1, max_length=8)
    observed: str = Field(min_length=1, max_length=8)
    count: int = Field(ge=1)


class PipelineConfusions(BaseModel):
    """Top des confusions d'un pipeline sur le corpus (tri : -count, paire).

    ``pairs`` est **tronquée** aux plus fréquentes : ``n_pairs`` (paires
    distinctes) et ``n_substitutions`` (leur total) disent sur quoi elle porte,
    pour qu'une liste de dix paires ne passe pas pour la décomposition des
    substitutions d'un corpus qui en compte douze (N7).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    pairs: tuple[CharConfusion, ...] = ()
    n_pairs: int = Field(ge=0)
    n_substitutions: int = Field(ge=0)


class WorstLine(BaseModel):
    """Une des pires lignes du corpus : où ça casse, texte à l'appui.

    Les extraits sont **verbatim** (tronqués) des représentations normalisées
    déjà chargées pour le scoring — aucun re-calcul au rendu.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    document_id: str = Field(min_length=1, max_length=256)
    line_index: int = Field(ge=0)
    cer: float = Field(ge=0)
    reference: str = Field(max_length=160)
    hypothesis: str = Field(max_length=160)


class HardDocument(BaseModel):
    """Document le plus difficile : CER moyen sur les pipelines scorés."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=256)
    mean_cer: float = Field(ge=0)
    n_pipelines: int = Field(ge=1)


#: Le chemin d'alignement des analyses qui **nomment** des éditions (confusions,
#: taxonomie, diff surligné) : celui de ``rapidfuzz`` (``Levenshtein.editops``).
#: Les comptes des métriques, eux, sont canoniques (``EditCounts.alignment_path``).
#: Les deux ne se décomposent pas l'un l'autre sur les ex æquo d'alignement
#: (« ab » → « ba » : canonique (2, 0, 0), RapidFuzz (0, 1, 1)) : ``matches_
#: canonical_counts`` dit si, sur **tous** les documents observés, la ventilation
#: S/D/I de l'analyse égale celle des comptes canoniques. Faux : l'analyse ne
#: prétend pas décomposer les S, D et I de la métrique voisine (révision n° 7).
AlignmentPath = Literal["rapidfuzz"]


class DiagnosticsPayload(BaseModel):
    """Diagnostic d'erreurs d'une vue : confusions, pires lignes, difficulté."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["diagnostics"] = "diagnostics"
    alignment_path: AlignmentPath = "rapidfuzz"
    matches_canonical_counts: bool = True
    metric: str = Field(min_length=1, max_length=128)
    confusions: tuple[PipelineConfusions, ...] = ()
    worst_lines: tuple[WorstLine, ...] = ()
    hardest_documents: tuple[HardDocument, ...] = ()


class CalibrationBin(BaseModel):
    """Bin de fiabilité : confiance moyenne vs exactitude observée.

    Bornes [``lower`` ; ``upper``[, sauf le dernier bin, fermé à 1,0
    (cf. ``evaluation.calibration``). Sa statistique suffisante est
    (``count``, ``correct``, ``confidence_sum``) — entiers et ``Fraction``
    exacte : deux histogrammes se combinent par addition, sans arrondi (M6).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    lower: float = Field(ge=0, le=1)
    upper: float = Field(ge=0, le=1)
    mean_confidence: float = Field(ge=0, le=1)
    accuracy: float = Field(ge=0, le=1)
    count: int = Field(ge=1)
    correct: int = Field(ge=0)
    confidence_sum: Fraction = Field(ge=0)


class PipelineCalibration(BaseModel):
    """Calibration des confidences d'un pipeline sur le corpus.

    ECE = Σ (n_b/N)·|acc_b − conf_b| ; MCE = max |acc_b − conf_b| sur les bins
    non vides. « Correct » = le mot du jeton, préparé par la vue, apparaît
    (multi-ensemble, exact) dans la référence préparée de même — proxy
    auditable, documenté. ``step`` nomme l'étape dont les confiances sont
    mesurées : celle que la vue note (D-285). Requis : un payload d'avant, qui
    pouvait prêter à un pipeline corrigé l'ECE de son OCR, est refusé plutôt
    que relu comme attribué.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    step: str = Field(min_length=1, max_length=128)
    n_tokens: int = Field(ge=1)
    ece: float = Field(ge=0, le=1)
    mce: float = Field(ge=0, le=1)
    bins: tuple[CalibrationBin, ...] = ()


class CalibrationPayload(BaseModel):
    """Fiabilité des auto-estimations moteur, par pipeline (vue texte)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["calibration"] = "calibration"
    n_bins: int = Field(ge=2)
    pipelines: tuple[PipelineCalibration, ...] = ()


class TaxonomyCount(BaseModel):
    """Occurrences d'une classe d'erreur."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str = Field(min_length=1, max_length=64)
    count: int = Field(ge=1)


class PipelineTaxonomy(BaseModel):
    """Répartition des classes d'erreurs d'un pipeline sur le corpus."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    total_errors: int = Field(ge=1)
    #: Classes présentes seulement, dans l'ordre canonique de ``CLASSES``.
    counts: tuple[TaxonomyCount, ...] = ()


class TaxonomyPayload(BaseModel):
    """Taxonomie d'erreurs d'une vue (classification par règles pures)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["taxonomy"] = "taxonomy"
    alignment_path: AlignmentPath = "rapidfuzz"
    matches_canonical_counts: bool = True
    #: Ordre canonique de rendu (vocabulaire fermé, cf. ``evaluation.taxonomy``).
    classes: tuple[str, ...] = ()
    pipelines: tuple[PipelineTaxonomy, ...] = ()


class HallucinatedBlock(BaseModel):
    """Segment contigu de la sortie sans correspondance dans le GT (mots ajoutés)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    start_token: int = Field(ge=0)
    end_token: int = Field(ge=0)
    text: str = Field(min_length=1, max_length=4000)


class PipelineHallucination(BaseModel):
    """Détection d'hallucination d'un pipeline sur **un document**.

    ``anchor_score`` = part des trigrammes de la sortie présents dans le GT (haut
    = ancré) ; ``length_ratio`` = caractères sortie / GT (>1,2 = signal) ;
    ``net_insertion_rate`` = mots de la sortie absents du GT / mots sortie ;
    ``blocks`` = segments inventés affichés. ``is_hallucinating`` = ancrage faible
    **ou** longueur anormale (seuils = conventions, cf. ``document_hallucination``).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    anchor_score: float = Field(ge=0, le=1)
    length_ratio: float = Field(ge=0)
    net_insertion_rate: float = Field(ge=0, le=1)
    gt_words: int = Field(ge=0)
    hyp_words: int = Field(ge=0)
    is_hallucinating: bool
    blocks: tuple[HallucinatedBlock, ...] = ()


class DocumentHallucination(BaseModel):
    """Analyse d'hallucination **d'un document**, par pipeline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=256)
    pipelines: tuple[PipelineHallucination, ...] = ()


class DocumentHallucinationPayload(BaseModel):
    """Hallucinations **par document** : ancrage + blocs inventés du détail document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["document_hallucination"] = "document_hallucination"
    documents: tuple[DocumentHallucination, ...] = ()


#: Plafond de caractères par texte embarqué (borne de sûreté ; une page dense
#: tient largement dessous — au-delà, tronqué). Le payload porte **tous** les
#: documents scorés (cf. ``DocumentTextsCollector``), pas seulement les pires.
_MAX_TEXT_CHARS = 40000


class DocumentTexts(BaseModel):
    """Textes complets d'**un** document (vérité-terrain + sortie par moteur).

    Embarqués pour **tous les documents scorés** (ordre pires-d'abord), chaque
    texte borné à ``_MAX_TEXT_CHARS`` (sûreté). Normalisés (mêmes représentations
    que le scoring) → le diff côte à côte reflète ce qui est mesuré.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=256)
    reference: str = Field(max_length=_MAX_TEXT_CHARS)
    #: ``(pipeline, hypothèse)`` ordonnés — pour le sélecteur de moteur du diff.
    hypotheses: tuple[tuple[str, str], ...] = ()


class DocumentTextsPayload(BaseModel):
    """Textes complets des pires documents d'une vue (diff pleine page, borné)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["document_texts"] = "document_texts"
    #: Le diff surligné suit l'alignement RapidFuzz ; rendu à côté du diff.
    alignment_path: AlignmentPath = "rapidfuzz"
    matches_canonical_counts: bool = True
    documents: tuple[DocumentTexts, ...] = ()


class DocumentLines(BaseModel):
    """CER **par ligne** d'un document, par pipeline (heatmap recentrée sur le doc).

    ``pipelines`` = ``(pipeline, CER de chaque ligne GT)`` ordonnés par pipeline
    (déterminisme). Les CER par ligne viennent de l'alignement Levenshtein des
    lignes (``aligned_line_cers``) — mêmes lignes que le scoring.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=256)
    pipelines: tuple[tuple[str, tuple[float, ...]], ...] = ()


class DocumentLinesPayload(BaseModel):
    """CER par ligne **par document** : heatmap positionnelle du détail document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["document_lines"] = "document_lines"
    documents: tuple[DocumentLines, ...] = ()


class PipelineConformity(BaseModel):
    """Scores de conformité HIPE d'un pipeline (vue ``hipe``).

    ``cmer``/``wmer`` micro = somme des comptes puis ratio ; macro = moyenne des
    scores par-document (``None``-exclus) — les deux conventions du scorer
    (SPEC_HIPE §4.1). ``delta_norm = cmer(raw) − cmer(hipe)`` : part d'erreur
    imputable à casse/ponctuation/formes mappées ; ``delta_heritage =
    cmer(heritage) − cmer(hipe)`` : part des seuls mappings patrimoniaux.
    ``n_missing`` = documents sans sortie scorée sur la vue ``hipe`` — exposé
    (jamais un silence) ; leur matérialisation « sortie vide = erreur max »
    (R-1.8) arrive avec le bilan de correction (les textes y sont disponibles).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    cmer_micro: float | None = None
    cmer_macro: float | None = None
    wmer_micro: float | None = None
    wmer_macro: float | None = None
    delta_norm: float | None = None
    delta_heritage: float | None = None
    n_missing: int = Field(default=0, ge=0)


class ConformityPayload(BaseModel):
    """Conformité HIPE d'un run : scores officiels + deltas de normalisation.

    Les noms exportés (``cmer_micro``…) suivent le scorer ; les vues sources
    sont nommées — chaque nombre a son profil (SPEC_HIPE §7.2).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["hipe"] = "hipe"
    hipe_view: str = Field(min_length=1, max_length=128)
    raw_view: str | None = Field(default=None, max_length=128)
    heritage_view: str | None = Field(default=None, max_length=128)
    pipelines: tuple[PipelineConformity, ...] = ()


class RegressionSample(BaseModel):
    """Une régression de correction : le LLM a dégradé ce document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=256)
    cmer_raw: float = Field(ge=0, le=1)
    cmer_corrected: float = Field(ge=0, le=1)
    delta: float


class OverNormalizedWord(BaseModel):
    """Un mot juste à l'OCR, dégradé par le correcteur (``∅`` = supprimé)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=256)
    reference: str = Field(max_length=64)
    corrected: str = Field(max_length=64)


class PipelineCorrection(BaseModel):
    """Bilan de correction d'un pipeline 2 étages (brut → corrigé), une vue.

    Tous les nombres dérivent de ``cmer`` par document sur les paires
    (GT, brut) et (GT, corrigé) — mêmes textes préparés que le scoring.
    R-1.8 : un étage absent est **matérialisé vide** (erreur maximale) et
    compté (``n_missing_*``) — jamais une exclusion silencieuse. Les taux
    valent ``None`` quand leur dénominateur est nul (jamais un faux zéro).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    n_documents: int = Field(ge=1)
    n_missing_raw: int = Field(default=0, ge=0)
    n_missing_corrected: int = Field(default=0, ge=0)
    #: Triplet de non-régression (Σ = 1) + pref = improvement − regression.
    improvement_rate: float = Field(ge=0, le=1)
    regression_rate: float = Field(ge=0, le=1)
    no_change_rate: float = Field(ge=0, le=1)
    pref_score: float = Field(ge=-1, le=1)
    n_catastrophic: int = Field(default=0, ge=0)
    catastrophic_rate: float = Field(ge=0, le=1)
    #: pcis (SPEC §4.2) : non borné → macro accompagnée de la médiane robuste
    #: et du compte des valeurs extrêmes (|pcis| > 1).
    pcis_macro: float | None = None
    pcis_median: float | None = None
    n_pcis_extreme: int = Field(default=0, ge=0)
    #: Ampleur d'intervention (Koynov 2025) : CCR = MER(brut ↔ corrigé).
    ccr: float | None = None
    change_ratio: float | None = None
    length_ratio: float | None = None
    n_overedited: int = Field(default=0, ge=0)
    #: Volume de texte inséré vs GT (R-1.3) : I/(H+S+D+I) sur (GT, corrigé).
    char_ins_ratio: float | None = None
    #: Documents dont cette part dépasse le seuil (« insertions lourdes ») —
    #: une part d'insertions, pas une détection d'hallucination (D-288).
    n_heavy_insertion: int = Field(default=0, ge=0)
    #: Absorption d'erreurs (multiset de mots GT) : flux corrigé vs introduit.
    errors_before: int = Field(default=0, ge=0)
    errors_after: int = Field(default=0, ge=0)
    corrected: int = Field(default=0, ge=0)
    introduced: int = Field(default=0, ge=0)
    kept_wrong: int = Field(default=0, ge=0)
    correction_rate: float | None = None
    introduction_rate: float | None = None
    net_improvement: int = 0
    corrected_samples: tuple[str, ...] = ()
    introduced_samples: tuple[str, ...] = ()
    #: Sur-normalisation (positionnelle) : mots OCR-justes dégradés.
    n_correct_ocr_words: int = Field(default=0, ge=0)
    n_over_normalized: int = Field(default=0, ge=0)
    over_normalization: float | None = None
    over_normalized_samples: tuple[OverNormalizedWord, ...] = ()
    #: Localité des modifications (R-2.6) : séquences d'éditions consécutives
    #: sur (GT, corrigé) — longues séquences = réécriture de passages.
    edit_run_median: float | None = None
    edit_run_max: int = Field(default=0, ge=0)
    edit_run_share: float | None = None
    worst_regressions: tuple[RegressionSample, ...] = ()


class CorrectionPayload(BaseModel):
    """Bilan de correction d'une vue : que vaut l'étage LLM des pipelines ?

    Présent seulement si la vue a scoré au moins un pipeline **2 étages**
    (un ``CORRECTED_TEXT`` produit) — un pipeline mono-étage n'a pas de
    « bilan de correction » (absence ≠ zéro muet). Les seuils sont portés
    par le payload : chaque drapeau est auditable.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["correction"] = "correction"
    #: Les suites d'éditions (séquences d'une même correction) suivent
    #: l'alignement de RapidFuzz ; les comptes S/D/I du bilan, eux, sont
    #: canoniques.
    alignment_path: AlignmentPath = "rapidfuzz"
    metric: str = Field(min_length=1, max_length=128)
    catastrophic_threshold: float = Field(gt=0)
    overedit_threshold: float = Field(gt=0)
    insertion_threshold: float = Field(gt=0)
    edit_run_threshold: int = Field(gt=0)
    pipelines: tuple[PipelineCorrection, ...] = ()


class CategoryBreakdown(BaseModel):
    """Restitution d'une catégorie de séquences (années, folios, montants…)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    category: str = Field(min_length=1, max_length=32)
    n_total: int = Field(ge=1)
    n_strict: int = Field(ge=0)
    n_value: int = Field(ge=0)
    strict_score: float = Field(ge=0, le=1)
    value_score: float = Field(ge=0, le=1)
    #: Formes GT perdues (lentille *value*), échantillon borné.
    lost: tuple[str, ...] = ()


class PipelineStructuredData(BaseModel):
    """Séquences numériques restituées par un pipeline, par catégorie présente."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    #: Catégories **présentes dans la GT** seulement, ordre canonique.
    categories: tuple[CategoryBreakdown, ...] = ()


class StructuredDataPayload(BaseModel):
    """Données structurées d'une vue : la survie des dates/folios/montants.

    Absent si la GT du corpus ne porte aucune séquence (adaptatif — la
    famille ne pollue pas un corpus moderne sans signal).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["structured_data"] = "structured_data"
    pipelines: tuple[PipelineStructuredData, ...] = ()


class MarkerPreservation(BaseModel):
    """Préservation d'un signe (ou d'une catégorie) sur le corpus (micro).

    ``sign`` porte soit le signe abréviatif (familles containment/positional),
    soit le **nom de catégorie** (familles agrégées par catégorie : imprimé
    ancien, archives modernes — ex. ``typographic_punctuation``).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    sign: str = Field(min_length=1, max_length=32)
    n_total: int = Field(ge=1)
    n_strict: int = Field(ge=0)
    n_expansion: int = Field(ge=0)


class PipelinePhilology(BaseModel):
    """Préservation d'une famille de marqueurs par un pipeline (signes présents).

    ``n_strict`` = forme exacte reproduite ; ``n_expansion`` = forme **ou**
    développement (``≥ n_strict``, borne optimiste — un mot courant peut compter
    comme développement, capé au total GT).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    family: str = Field(min_length=1, max_length=32)
    n_total: int = Field(ge=1)
    n_strict: int = Field(ge=0)
    n_expansion: int = Field(ge=0)
    markers: tuple[MarkerPreservation, ...] = ()


class PhilologyPayload(BaseModel):
    """Préservation des marqueurs philologiques d'une vue (diplomatique vs
    modernisant). Absent si la GT du corpus n'en porte aucun (adaptatif)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["philology"] = "philology"
    pipelines: tuple[PipelinePhilology, ...] = ()


class PipelineRomanNumerals(BaseModel):
    """Restitution des numéraux romains d'un pipeline en **5 statuts**.

    Un numéral de la GT est restitué selon le premier statut applicable :
    ``strict_preserved`` (forme exacte), ``case_changed`` (``xiv`` → ``XIV``),
    ``j_dropped`` (``viij`` → ``viii``), ``converted_to_arabic`` (``XIV`` → ``14``)
    ou ``lost``. Les 4 premiers **préservent la valeur** ; leur somme sur
    ``n_total`` = score *valeur*, ``strict_preserved / n_total`` = score *strict*
    (les deux scores du verdict 4a, dérivés ici sans double comptage — R1).
    Les 5 compteurs somment à ``n_total`` (invariant).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    n_total: int = Field(ge=1)
    strict_preserved: int = Field(ge=0)
    case_changed: int = Field(ge=0)
    j_dropped: int = Field(ge=0)
    converted_to_arabic: int = Field(ge=0)
    lost: int = Field(ge=0)
    #: Formes GT perdues (échantillon borné, verbatim).
    lost_samples: tuple[str, ...] = ()


class RomanNumeralsPayload(BaseModel):
    """Numéraux romains d'une vue : la valeur a-t-elle survécu, et sous quelle
    forme ? Absent si la GT du corpus n'en porte aucun (adaptatif).

    Payload **dédié** (≠ `PhilologyPayload`) : le modèle 5-statuts ne se mappe
    pas sur la lentille strict/expansion des marqueurs ; le forcer serait un
    hack. Rendu par la même section « Philologie ».
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["roman"] = "roman"
    pipelines: tuple[PipelineRomanNumerals, ...] = ()


class ModernizedVariant(BaseModel):
    """Forme produite par le moteur pour un token GT (``∅`` = mot supprimé)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    form: str = Field(min_length=1, max_length=64)
    count: int = Field(ge=1)


class ModernizedToken(BaseModel):
    """Un token GT et son taux de réécriture par un pipeline (corpus, micro).

    ``rate = n_modernized / n_total`` ∈ ]0,1] — seuls les tokens **réellement
    réécrits au moins une fois** sont embarqués (sinon la table déborderait du
    vocabulaire entier). ``variants`` = formes produites, triées (-count, forme).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    token: str = Field(min_length=1, max_length=64)
    n_total: int = Field(ge=1)
    n_modernized: int = Field(ge=1)
    rate: float = Field(gt=0, le=1)
    variants: tuple[ModernizedVariant, ...] = ()


class PipelineTextualFidelity(BaseModel):
    """Fidélité textuelle d'un pipeline : tokens rares restitués + réécriture.

    ``rare_recall`` = Σ min(occ. GT, occ. hyp) / occurrences rares de la GT
    (multiset, borne le rappel par la multiplicité) ; ``None`` si la GT du
    pipeline ne porte aucun token rare (non applicable). ``missed`` = échantillon
    borné des tokens rares manqués (multiplicité incluse).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    n_rare_reference: int = Field(ge=0)
    n_rare_recalled: int = Field(ge=0)
    rare_recall: float | None = Field(default=None, ge=0, le=1)
    missed: tuple[str, ...] = ()
    modernization: tuple[ModernizedToken, ...] = ()


class TextualFidelityPayload(BaseModel):
    """Fidélité textuelle d'une vue : tokens rares + modernisation lexicale.

    Deux lectures complémentaires du même alignement mot-à-mot : le **rappel des
    tokens rares** (noms propres, toponymes — ce qui compte en prosopographie,
    invisible au CER global) et la **modernisation lexicale** (quelles formes
    historiques le moteur réécrit — diagnostic de prompt LLM). ``max_freq`` borne
    la rareté (≤ 2 = hapax + dis legomena), inscrit pour audit.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["textual_fidelity"] = "textual_fidelity"
    #: L'alignement mot-à-mot est celui de RapidFuzz (``alignment_path``).
    alignment_path: AlignmentPath = "rapidfuzz"
    max_freq: int = Field(ge=1)
    pipelines: tuple[PipelineTextualFidelity, ...] = ()


class EngineTokenRecall(BaseModel):
    """Rappel multiset des tokens GT par un pipeline **seul** (corpus entier)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    recall: float = Field(ge=0, le=1)


class ComplementarityDocument(BaseModel):
    """Écart oracle − meilleur moteur sur un document (où l'ensemble gagnerait)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=256)
    oracle_recall: float = Field(ge=0, le=1)
    best_single_recall: float = Field(ge=0, le=1)
    absolute_gap: float = Field(ge=0, le=1)


class InterEngineComplementarity(BaseModel):
    """Oracle bag-of-words (union des moteurs) vs meilleur moteur seul.

    ``oracle_recall = Σ_token max_moteur(min(occ. GT, occ. moteur)) / Σ occ. GT``
    — **borne supérieure optimiste** : multiset (multiplicité respectée) mais
    **ordre ignoré** ; un vote séquentiel réel ferait au mieux autant, en
    général moins. ``relative_gap`` = part des erreurs du meilleur moteur
    qu'un ensemble pourrait théoriquement rattraper
    (``absolute_gap / (1 − best)``, clampé [0,1]). Les documents dont la GT ne
    porte aucun token sont **exclus** du dénominateur (R10 : jamais un rappel
    1.0 sur GT vide).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    n_documents: int = Field(ge=1)
    n_reference_tokens: int = Field(ge=1)
    oracle_recall: float = Field(ge=0, le=1)
    best_single_recall: float = Field(ge=0, le=1)
    best_engine: str = Field(min_length=1, max_length=128)
    absolute_gap: float = Field(ge=0, le=1)
    relative_gap: float = Field(ge=0, le=1)
    #: Triés par pipeline — ordre déterministe.
    per_engine_recall: tuple[EngineTokenRecall, ...] = ()
    #: Plus forts écarts oracle − meilleur (tri −gap puis doc), échantillon borné.
    per_document: tuple[ComplementarityDocument, ...] = ()


class TaxonomyDivergencePair(BaseModel):
    """JS-divergence (bits, [0,1]) entre les profils d'erreurs de deux pipelines."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    a: str = Field(min_length=1, max_length=128)
    b: str = Field(min_length=1, max_length=128)
    divergence: float = Field(ge=0, le=1)


class InterEngineDivergence(BaseModel):
    """Matrice de divergence taxonomique paire-à-paire (symétrique).

    ``pairs`` = triangle supérieur (``a < b`` par nom), diagonale (nulle)
    omise ; ``max_pair`` = la paire la plus divergente, ``None`` si toutes les
    paires sont à divergence nulle (profils identiques — aucune « paire la
    plus divergente » à nommer).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pairs: tuple[TaxonomyDivergencePair, ...]
    max_pair: TaxonomyDivergencePair | None = None


class InterEnginePayload(BaseModel):
    """Analyse inter-moteurs d'une vue : complémentarité + divergence.

    Deux lectures de « les moteurs se trompent-ils pareil ? » : l'**oracle**
    (que rattraperait un ensemble ?) sur les tokens GT, et la **divergence JS**
    sur les distributions de classes d'erreurs **déjà comptées** par la
    taxonomie de la même vue (zéro re-classification). Chaque bloc est ``None``
    quand son préalable manque (< 2 pipelines, GT sans token, taxonomie
    absente) — jamais un zéro muet.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["inter_engine"] = "inter_engine"
    complementarity: InterEngineComplementarity | None = None
    taxonomy_divergence: InterEngineDivergence | None = None


class LinePercentiles(BaseModel):
    """Percentiles de la distribution des CER par ligne (interpolation linéaire)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    p50: float = Field(ge=0)
    p75: float = Field(ge=0)
    p90: float = Field(ge=0)
    p95: float = Field(ge=0)
    p99: float = Field(ge=0)


class CatastrophicRate(BaseModel):
    """Part des lignes « catastrophiques » : CER **≥ seuil** (seuil inclus).

    Le seuil 1.0 compte les lignes totalement perdues (CER plafonné à 1.0) —
    le ``>`` strict de la source le laissait à zéro pour toujours.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    threshold: float = Field(gt=0)
    count: int = Field(ge=0)
    rate: float = Field(ge=0, le=1)


class PipelineLines(BaseModel):
    """Distribution du CER par ligne d'un pipeline (lignes GT du corpus poolées).

    Lignes appariées par alignement Levenshtein **sur les listes de lignes**
    (une insertion/suppression ne décale pas les suivantes) ; ligne GT sans
    correspondance → CER 1.0 ; lignes hypothèse en trop ignorées. Agrégat
    **micro** : toutes les lignes du corpus dans une seule distribution (pas
    une moyenne de statistiques par document). ``gini`` : 0 = erreurs
    uniformes, 1 = concentrées sur quelques lignes. ``heatmap`` = CER moyen
    par tranche de position relative dans le document (``None`` = tranche
    sans ligne, jamais un faux zéro).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    line_count: int = Field(ge=1)
    mean_cer: float = Field(ge=0)
    gini: float = Field(ge=0, le=1)
    percentiles: LinePercentiles
    catastrophic: tuple[CatastrophicRate, ...] = ()
    heatmap: tuple[float | None, ...] = ()


class LinesPayload(BaseModel):
    """Distribution des erreurs par ligne d'une vue.

    Le CER document noie la répartition : 5 % d'erreurs uniformes (correction
    rapide partout) et 5 % concentrées en lignes détruites (re-saisie locale)
    ne se relisent pas pareil. **Absent si la normalisation de la vue écrase
    les sauts de ligne** (profil « à plat ») — une distribution par ligne d'un
    texte aplati serait un chiffre trompeur, pas une mesure.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["lines"] = "lines"
    heatmap_bins: int = Field(ge=2)
    pipelines: tuple[PipelineLines, ...] = ()


class EntityCategoryScore(BaseModel):
    """Précision/rappel/F1 d'une catégorie d'entité (PER, LOC, DATE…).

    ``None`` = dénominateur nul : une catégorie seulement prédite (support 0)
    a P = 0 et R indéfini (M3).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str = Field(min_length=1, max_length=32)
    precision: float | None = Field(ge=0, le=1)
    recall: float | None = Field(ge=0, le=1)
    f1: float | None = Field(ge=0, le=1)
    #: Entités GT de la catégorie (TP + FN) — l'assiette du rappel.
    support: int = Field(ge=0)


class EntityMention(BaseModel):
    """Une entité non appariée (manquée côté GT, ou hallucinée côté sortie)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str = Field(min_length=1, max_length=32)
    text: str = Field(max_length=128)


class PipelineNer(BaseModel):
    """Précision sur entités nommées d'un pipeline (micro global + par catégorie).

    Appariement IoU ≥ seuil sur des spans **reprojetés en coordonnées GT**
    (R14 — sans quoi le F1 mesurerait le profil d'insertion/délétion de l'OCR
    amont, pas la survie des entités). ``hallucinated`` = entités produites
    sans correspondance GT (utile pour les VLM/LLM qui inventent) ; ``missed``
    = entités GT non retrouvées. La métrique mesure **conjointement** OCR + NER
    (le modèle d'extraction faillit aussi) — limite documentée dans la section.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    n_reference: int = Field(ge=1)
    true_positives: int = Field(ge=0)
    false_positives: int = Field(ge=0)
    false_negatives: int = Field(ge=0)
    #: ``None`` sans aucune entité prédite (tp + fp = 0).
    precision: float | None = Field(ge=0, le=1)
    recall: float = Field(ge=0, le=1)
    f1: float = Field(ge=0, le=1)
    #: Catégories présentes (TP+FN+FP > 0), ordre alphabétique.
    per_category: tuple[EntityCategoryScore, ...] = ()
    missed: tuple[EntityMention, ...] = ()
    hallucinated: tuple[EntityMention, ...] = ()


class NerPayload(BaseModel):
    """Précision sur entités nommées d'une vue : la survie des noms propres.

    Présent seulement si au moins un pipeline a une GT entités **et** une
    sortie entités (vue déclarant ``ner_f1``). Absent sinon (adaptatif — pas
    de colonne vide sur un corpus sans entités).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["ner"] = "ner"
    iou_threshold: float = Field(gt=0, le=1)
    pipelines: tuple[PipelineNer, ...] = ()


class EngineWordError(BaseModel):
    """Échecs d'un pipeline sur un mot GT : compte + forme produite dominante.

    ``count`` = occurrences où ce pipeline n'a **pas** restitué le mot GT (tags
    ``replace``/``delete`` de l'alignement mot-à-mot). ``variant`` = forme produite
    **dominante** *verbatim* (``∅`` = mot supprimé) : la matière de la confusion,
    embarquée pour le graphe « mot → variante produite » (incrément ultérieur,
    même payload). Rien d'inventé — la variante sort de la sortie du moteur (D-094).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    count: int = Field(ge=1)
    variant: str = Field(min_length=1, max_length=64)


class WordError(BaseModel):
    """Un mot GT raté par ≥ 1 pipeline : total, détail par moteur, regroupement.

    ``word`` = mot **verbatim** de la GT (minuscule — tokenisation partagée de la
    couche). ``per_engine`` est **creux** : seuls les moteurs qui ratent le mot y
    figurent (un moteur absent = 0 raté). ``group`` classe le recoupement
    inter-moteurs : ``universal`` (tous les pipelines observés ratent le mot —
    difficulté de la *matière*), ``engine_specific`` (un seul — faiblesse *moteur*),
    ``partial`` (un sous-ensemble).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    word: str = Field(min_length=1, max_length=64)
    total_errors: int = Field(ge=1)
    per_engine: tuple[EngineWordError, ...] = ()
    group: Literal["universal", "engine_specific", "partial"]


class WordErrorPayload(BaseModel):
    """Carte des mots d'une vue : quels mots GT chaque moteur ne restitue pas.

    Le CER dit *combien* d'erreurs, pas *lesquelles*. Ici l'alignement mot-à-mot
    (même mécanique que ``textual_fidelity``) est **croisé** sur les pipelines :
    par mot GT, le nombre d'échecs **par moteur** + une signature de regroupement.
    ``pipelines`` = moteurs ayant produit du texte (base du croisement, ≥ 2) ;
    ``words`` triés (-total, mot) et **capés** aux plus durs. Absent si < 2
    pipelines ou aucune erreur (jamais une carte vide). L'appariement dépend de la
    **normalisation de la vue** ; une fusion/scission de mots est une limite de
    l'alignement (documentée dans la section).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["word_errors"] = "word_errors"
    #: Les mots ratés suivent l'alignement de RapidFuzz (``alignment_path``),
    #: non les comptes canoniques des métriques ; rendu à côté de la carte.
    alignment_path: AlignmentPath = "rapidfuzz"
    pipelines: tuple[str, ...] = Field(min_length=2)
    words: tuple[WordError, ...] = ()


#: Ce qu'un signe signalé dit de sa source : ``reference_only`` — présent dans la
#: vérité terrain, dans aucune sortie (convention de la VT, ou défaut de la VT) ;
#: ``several`` — signalé pour au moins deux pipelines (convention probable) ;
#: ``one`` — signalé pour un seul (convention de ce moteur, ou son défaut).
SignVerdict = Literal["reference_only", "several", "one"]


class PipelineSign(BaseModel):
    """Un signe vu dans les sorties d'un pipeline : total et documents concernés.

    ``flagged`` : l'écart avec la référence franchit les seuils du payload, la
    référence étant restreinte aux documents que **ce** pipeline a rendus.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    count: int = Field(ge=0)
    documents: int = Field(ge=0)
    flagged: bool


class SignRow(BaseModel):
    """Un signe signalé : ses comptes dans la référence et dans chaque pipeline.

    ``sign`` est un caractère, ou un contexte d'espace : « ␣; » (espace avant le
    point-virgule), « «␣ » (espace après le guillemet ouvrant). Les comptes de la
    référence portent sur tous les documents observés.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    sign: str = Field(min_length=1, max_length=8)
    reference_count: int = Field(ge=0)
    reference_documents: int = Field(ge=0)
    verdict: SignVerdict
    pipelines: tuple[PipelineSign, ...] = ()


class SignInventoryPayload(BaseModel):
    """Inventaire des signes d'une vue texte : les écarts à sens unique.

    Compte, dans la référence et dans chaque sortie, les caractères qui ne sont ni
    lettre, ni chiffre, ni blanc, et les espaces collées à la ponctuation. Un signe
    est **signalé** pour un pipeline quand le côté le plus fréquent compte au moins
    ``min_count`` occurrences dans au moins ``min_documents`` documents, et que
    ``(max + 1) / (min + 1) >= ratio`` (un côté à zéro y suffit). Une heuristique,
    sans équivalent publié : elle désigne des écarts probablement de convention
    d'écriture, à trancher avant de lire les chiffres — elle ne le démontre pas.
    ``signs`` : triés (-pipelines signalés, -compte max, signe) et plafonnés ;
    ``n_flagged`` les compte avant le plafond.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["sign_inventory"] = "sign_inventory"
    min_count: int = Field(ge=1)
    min_documents: int = Field(ge=1)
    ratio: float = Field(gt=1)
    n_documents: int = Field(ge=0)
    n_flagged: int = Field(ge=1)
    pipelines: tuple[str, ...] = Field(min_length=1)
    signs: tuple[SignRow, ...] = ()


class ErrorTypeInfo(BaseModel):
    """Un type d'erreur rencontré dans ``error_shares`` : sa nature et ses
    libellés, écrits une fois pour tout le payload (le rapport ne lit que lui)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    error_type: str = Field(min_length=1, max_length=64)
    nature: Literal["convention", "truth", "error"]
    label_fr: str = Field(min_length=1)
    label_en: str = Field(min_length=1)


class ErrorTypeCount(BaseModel):
    """Les occurrences d'un type chez un pipeline, et leur coût en éditions
    (substitutions + suppressions + insertions)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    error_type: str = Field(min_length=1, max_length=64)
    occurrences: int = Field(ge=1)
    edits: int = Field(ge=1)


class PipelineErrorShares(BaseModel):
    """Un pipeline : ses éditions et sa longueur de référence (celles de la
    statistique publiée), la part de chaque type, ses sorties tronquées."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    documents: int = Field(ge=0)
    #: Unités publiées sans texte noté (un échec noté comme une page vide sous
    #: ``failure_policy: empty_page`` : la notation n'a comparé aucun texte) : hors
    #: de ces parts, comptées ici pour que le rapport le dise.
    missing_documents: int = Field(default=0, ge=0)
    reference_length: int = Field(ge=0)
    edits: int = Field(ge=0)
    #: Documents dont la sortie compte moins de ``truncation_threshold`` fois les
    #: caractères de la référence (non vide).
    truncated_documents: int = Field(ge=0)
    #: Triés (-éditions, type) ; leurs éditions somment à ``edits``.
    types: tuple[ErrorTypeCount, ...] = ()

    @model_validator(mode="after")
    def _types_sum_to_edits(self) -> Self:
        if sum(t.edits for t in self.types) != self.edits:
            raise ValueError(
                f"{self.pipeline} : les éditions des types ne somment pas à "
                f"{self.edits}."
            )
        return self


class ErrorSharesPayload(BaseModel):
    """La part de chaque type d'erreur dans le taux de chaque pipeline, d'une vue.

    Les occurrences sont les blocs d'éditions de l'alignement canonique des textes
    **notés** (le même que le CER publié) ; le type est celui de la première règle
    de ``error_types.yaml`` qui la reconnaît (``types_digest`` : l'empreinte du
    fichier), sa nature dit s'il s'agit d'une convention d'écriture, d'un défaut de
    la vérité terrain ou d'une lecture fausse. Les éditions des types somment, à
    l'unité, aux éditions du CER publié : la part d'un type est ``edits /
    reference_length``, et le taux sans les conventions retire celles de nature
    ``convention``. Rien n'est recalculé : ce sont les mêmes éditions, rangées.

    ``truncation_threshold`` et ``reference_pipeline`` : la lecture déclarée par la
    spec (``EvaluationSpec.risk_profile``), que lit la section du profil de risque.

    ``excluded`` : ``"grapheme"`` quand la vue compte en graphèmes (D-455, défaut)
    et qu'un texte noté a un graphème de plusieurs points de code : les éditions
    (en graphèmes) et les occurrences (en points de code) ne sommeraient plus au
    taux publié. Le payload ne range alors rien (``pipelines`` vide) et les
    sections le disent ; absent du JSON sinon.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["error_shares"] = "error_shares"
    metric: str = Field(min_length=1, max_length=64)
    types_digest: str = Field(min_length=1)
    truncation_threshold: float = Field(gt=0, lt=1)
    reference_pipeline: str | None = None
    types: tuple[ErrorTypeInfo, ...] = ()
    pipelines: tuple[PipelineErrorShares, ...] = ()
    excluded: Literal["grapheme"] | None = None

    @model_serializer(mode="wrap")
    def _omit_not_excluded(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.excluded is None:
            data.pop("excluded", None)
        return data

    @model_validator(mode="after")
    def _types_are_described(self) -> Self:
        if (self.excluded is None) == (not self.pipelines):
            raise ValueError(
                "des pipelines si et seulement si la vue n'est pas exclue."
            )
        known = {t.error_type for t in self.types}
        used = {c.error_type for p in self.pipelines for c in p.types}
        if used - known:
            raise ValueError(f"types sans description : {sorted(used - known)}.")
        return self


#: Union des payloads, discriminée par ``kind`` — s'élargit d'un membre par
#: famille, dans le même commit que le calcul et le consommateur.
#: Extrait d'une ligne montrée au rapport. Court : ce qu'on lit d'un coup d'œil.
_MAX_LINE_CHARS = 300

#: Lignes montrées en exemple par pipeline. Un rapport n'est pas un journal :
#: au-delà, on ne lit plus, on fait défiler.
_MAX_DECISION_SAMPLES = 40


class DecisionReasonCount(BaseModel):
    """Combien de lignes portent un code (refus, repli ou motif de relecture)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(min_length=1, max_length=128)
    n: int = Field(ge=0)


class DecisionReviewReason(BaseModel):
    """Motif de relecture transmis par le correcteur, sans le réinterpréter."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(min_length=1, max_length=128)
    detail: str | None = Field(default=None, max_length=_MAX_LINE_CHARS)


#: Les classes **déclarées** d'une ligne de correction structurée (§ 2.1 f) :
#: disjointes. ``corrected`` (hors ``review_required``), ``review_required``,
#: ``abstained`` (source proposée inchangée), ``refused`` (refus technique, avec
#: son code), ``fallback`` (repli, incident d'exécution, avec son code).
LineClass = Literal["corrected", "review_required", "abstained", "refused", "fallback"]


class DecisionSample(BaseModel):
    """Une ligne, son avant, son après, sa classe déclarée et son motif."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=256)
    page_id: str = Field(min_length=1, max_length=256)
    line_id: str = Field(min_length=1, max_length=256)
    line_class: LineClass
    source_text: str = Field(max_length=_MAX_LINE_CHARS)
    final_text: str = Field(max_length=_MAX_LINE_CHARS)
    reason_code: str | None = Field(default=None, max_length=128)
    reason_detail: str | None = Field(default=None, max_length=_MAX_LINE_CHARS)
    review_reasons: tuple[DecisionReviewReason, ...] = ()


class PipelineDecisions(BaseModel):
    """Bilan des décisions d'un pipeline correcteur, **tel que l'adaptateur le
    déclare** : la classe de chaque ligne vient de lui et n'est jamais déduite
    d'une comparaison de textes (D6).

    Les classes sont **disjointes** : ``corrected`` n'inclut pas
    ``review_required``, et le total des corrections est leur somme. Les trois
    premières sont des décisions du correcteur ; ``refused`` (garde-fou ou
    revue : la source est gardée, avec son code) est une décision valide, pas
    une panne ; ``fallback`` est un incident d'exécution (aucune proposition
    exploitable) qui rend l'étape **partielle**.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    #: ``not_declared`` : l'exécuteur n'a pas déclaré les issues de lignes d'une
    #: unité (cache de format 3, unité relue sans déclaration) ou le sidecar ne
    #: porte pas la classe de ses lignes (N3). Une unité dont **une** ligne au
    #: moins n'a pas de classe est entièrement non déclarée — un compte partiel
    #: sous-compterait sans le dire — et le pipeline qui en porte une l'est
    #: aussi. Aucun compte n'est alors publié : ``None``, jamais un zéro.
    #: Obligatoire : un statut facultatif laisserait lire « absent » comme
    #: « déclaré ».
    status: Literal["declared", "not_declared"]
    n_lines: int | None = Field(ge=0)
    corrected: int | None = Field(ge=0)
    review_required: int | None = Field(ge=0)
    abstained: int | None = Field(ge=0)
    #: Refus techniques par code, triés.
    refused: tuple[DecisionReasonCount, ...] = ()
    #: Replis (incidents d'exécution) par code, triés.
    fallback: tuple[DecisionReasonCount, ...] = ()
    review_reasons: tuple[DecisionReasonCount, ...] = ()
    samples: tuple[DecisionSample, ...] = ()

    @model_validator(mode="after")
    def _counts_follow_the_status(self) -> Self:
        counts = (self.n_lines, self.corrected, self.review_required, self.abstained)
        if self.status == "not_declared":
            if (
                any(c is not None for c in counts)
                or self.refused
                or self.fallback
                or self.review_reasons
                or self.samples
            ):
                raise ValueError("des classes non déclarées ne portent aucun compte")
        elif any(c is None for c in counts):
            raise ValueError("des classes déclarées portent leurs quatre comptes")
        return self


class DecisionsPayload(BaseModel):
    """Ce qu'un correcteur a changé, refusé de changer, et pourquoi."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["decisions"] = "decisions"
    pipelines: tuple[PipelineDecisions, ...] = ()


AnalysisPayload = Annotated[
    PairedInferencePayload
    | RankAnalysesPayload
    | EconomicsPayload
    | DiagnosticsPayload
    | CalibrationPayload
    | TaxonomyPayload
    | DocumentHallucinationPayload
    | DocumentTextsPayload
    | DocumentLinesPayload
    | RegionTypesPayload
    | RegionAttributionPayload
    | SegmentationTriagePayload
    | SegmentationOverlaysPayload
    | LayoutViewsPayload
    | ConformityPayload
    | CorrectionPayload
    | StructuredDataPayload
    | PhilologyPayload
    | RomanNumeralsPayload
    | TextualFidelityPayload
    | InterEnginePayload
    | LinesPayload
    | NerPayload
    | WordErrorPayload
    | SignInventoryPayload
    | ErrorSharesPayload
    | DecisionsPayload
    | ComparisonPayload
    | InventionPayload,
    Field(discriminator="kind"),
]


class Analysis(BaseModel):
    """Une analyse adressée : portée + vue (+ pipeline/document si local)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    scope: Literal["corpus", "pipeline", "document"]
    view: str = Field(min_length=1, max_length=128)
    pipeline: str | None = Field(default=None, max_length=128)
    document_id: str | None = Field(default=None, max_length=256)
    payload: AnalysisPayload


__all__ = [
    "Analysis",
    "AnalysisPayload",
    "CalibrationBin",
    "CalibrationPayload",
    "CatastrophicRate",
    "CategoryBreakdown",
    "AlignmentPath",
    "CharConfusion",
    "ComplementarityDocument",
    "ConformityPayload",
    "CorrectionPayload",
    "DecisionReasonCount",
    "DecisionReviewReason",
    "DecisionSample",
    "DecisionsPayload",
    "DiagnosticsPayload",
    "EconomicsPayload",
    "EngineTokenRecall",
    "EngineWordError",
    "EntityCategoryScore",
    "EntityMention",
    "HardDocument",
    "InterEngineComplementarity",
    "InterEngineDivergence",
    "InterEnginePayload",
    "LineClass",
    "LinePercentiles",
    "LinesPayload",
    "MarginalCost",
    "MarkerPreservation",
    "ModernizedToken",
    "ModernizedVariant",
    "NerPayload",
    "OverNormalizedWord",
    "PairedInferencePayload",
    "PhilologyPayload",
    "PipelineDecisions",
    "PipelineCalibration",
    "PipelineConformity",
    "PipelineConfusions",
    "PipelineCorrection",
    "PipelineEconomics",
    "PipelineLines",
    "PipelineNer",
    "PipelinePhilology",
    "PipelineRomanNumerals",
    "PipelineStructuredData",
    "PipelineTaxonomy",
    "PipelineTextualFidelity",
    "RankAnalysesPayload",
    "RegressionSample",
    "RomanNumeralsPayload",
    "SignInventoryPayload",
    "ErrorSharesPayload",
    "ErrorTypeCount",
    "ErrorTypeInfo",
    "PipelineErrorShares",
    "SignRow",
    "SignVerdict",
    "PipelineSign",
    "StructuredDataPayload",
    "TaxonomyCount",
    "TaxonomyDivergencePair",
    "TaxonomyPayload",
    "TextualFidelityPayload",
    "WordError",
    "WordErrorPayload",
    "WorstLine",
]
