"""Les payloads du contrôle qualité de la segmentation (QC segmentation Q5c, Q8,
Q9b ; D-326 à D-330) — couche 3.

Sortis de ``analysis`` (budget de fichier) : ``analysis.AnalysisPayload`` les
réunit dans l'union des payloads ; leurs producteurs (``region_types``,
``region_attribution``, ``triage``, ``overlays``) et leurs lecteurs (rapport,
exports) les importent d'ici.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RegionTypeCounts(BaseModel):
    """Les régions de la VT d'**un** type (vocabulaire commun), pour un pipeline.

    ``regions`` : régions feuilles localisées de la VT ; ``unpaired`` : sans
    correspondant dans la bijection (``region_detection``) ; ``uncovered`` : moins de
    la moitié de leur aire sous une région de la sortie — le bloc **oublié** (une
    région fusionnée avec sa voisine est sans paire, mais couverte) ; ``chars`` /
    ``uncovered_chars`` : leurs caractères."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    region_type: str = Field(min_length=1, max_length=64)
    regions: int = Field(ge=0)
    unpaired: int = Field(ge=0)
    uncovered: int = Field(ge=0)
    chars: int = Field(ge=0)
    uncovered_chars: int = Field(ge=0)


class RegionTypesPayload(BaseModel):
    """Régions de la VT manquées, **par type** de région (QC segmentation Q5c,
    D-326) : une colonne de texte oubliée et une publicité écartée ne pèsent pas
    pareil dans le tri. Le type est celui que la VT **déclare**, ramené au
    vocabulaire commun (``evaluation.region_types``)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["region_types"] = "region_types"
    rows: tuple[RegionTypeCounts, ...] = ()


class RegionAttribution(BaseModel):
    """Une région de la VT dans la sortie d'un pipeline (QC segmentation Q8b,
    D-328) : son texte (``errors`` sur ``chars`` ; ``None`` pour une sortie sans
    texte) et ses lignes manquées, coupées, fusionnées, traversantes.
    ``region_id`` ``None`` : le texte de la sortie qui ne recouvre aucune région."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    document_id: str = Field(min_length=1, max_length=256)
    page: int = Field(ge=0)
    region_id: str | None = Field(default=None, max_length=256)
    region_type: str | None = Field(default=None, max_length=64)
    chars: int = Field(ge=0)
    errors: int | None = Field(default=None, ge=0)
    lines: int = Field(ge=0)
    missed: int = Field(ge=0)
    split: int = Field(ge=0)
    merged: int = Field(ge=0)
    crossing: int = Field(ge=0)


class RegionAttributionPayload(BaseModel):
    """L'attribution des erreurs de segmentation par région de la VT, une ligne par
    (pipeline, document, page, région) — ``evaluation.region_attribution``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["region_attribution"] = "region_attribution"
    rows: tuple[RegionAttribution, ...] = ()


TriageLabel = Literal["keep", "resegment", "undetermined", "unmeasured"]


OverlayRole = Literal["truth", "kept", "resegmented"]


class OverlayLayer(BaseModel):
    """Les lignes d'une mise en page sur une page superposée (QC Q9b, D-330),
    ``(x0, y0, x1, y1)`` dans un repère de largeur 1000 et de hauteur ``height`` (les
    proportions de la page). ``truncated`` : au-delà du plafond de boîtes, les
    suivantes sont omises."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    role: OverlayRole
    height: int = Field(ge=1)
    boxes: tuple[tuple[int, int, int, int], ...] = ()
    truncated: bool = False


class PageOverlay(BaseModel):
    """Une page parmi les plus coûteuses du tri, et ses calques."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=256)
    cost: float | None = None
    label: TriageLabel
    layers: tuple[OverlayLayer, ...] = ()


class SegmentationOverlaysPayload(BaseModel):
    """La géométrie des pages les plus coûteuses (``evaluation.overlays``)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["segmentation_overlays"] = "segmentation_overlays"
    pages: tuple[PageOverlay, ...] = ()


class PageTriage(BaseModel):
    """Le coût de la segmentation d'une page, et son étiquette (QC Q8, D-327).

    Taux en fraction (0,02 = 2 points). ``cost`` = taux(kept) − taux(ideal) ;
    ``low``/``high`` : ses bornes au niveau de la règle ; ``gain`` = taux(kept) −
    taux(resegmented). ``unmeasured`` : un des deux pipelines sans note complète,
    ou une page sans caractère de référence — aucune valeur."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=256)
    stratum: str | None = Field(default=None, max_length=128)
    cluster: str | None = Field(default=None, max_length=256)
    label: TriageLabel
    reference_length: int = Field(default=0, ge=0)
    rate_kept: float | None = None
    rate_ideal: float | None = None
    rate_resegmented: float | None = None
    cost: float | None = None
    low: float | None = None
    high: float | None = None
    gain: float | None = None


class StratumTriage(BaseModel):
    """Une strate (``None`` : les pages sans strate) : effectifs par étiquette,
    coût médian des pages, coût micro (Σ éditions / Σ caractères) et son intervalle
    par **grappe** (changement de signe, unités = grappes)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    stratum: str | None = Field(default=None, max_length=128)
    keep: int = Field(ge=0)
    resegment: int = Field(ge=0)
    undetermined: int = Field(ge=0)
    unmeasured: int = Field(ge=0)
    clusters: int = Field(ge=0)
    median_cost: float | None = None
    cost: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    n_draws: int | None = Field(default=None, ge=1)


class SegmentationTriagePayload(BaseModel):
    """Le tri des pages du contrôle de segmentation, **avec sa règle** : seuil,
    niveau et pipelines sont publiés à côté des étiquettes (plan § 8.3)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["segmentation_triage"] = "segmentation_triage"
    metric: str = Field(min_length=1, max_length=128)
    kept: str = Field(min_length=1, max_length=128)
    ideal: str = Field(min_length=1, max_length=128)
    resegmented: str | None = Field(default=None, max_length=128)
    threshold: float = Field(ge=0, le=1)
    confidence: float = Field(gt=0.5, lt=1)
    pages: tuple[PageTriage, ...] = ()
    strata: tuple[StratumTriage, ...] = ()


__all__ = [
    "OverlayLayer",
    "OverlayRole",
    "PageOverlay",
    "PageTriage",
    "RegionAttribution",
    "RegionAttributionPayload",
    "RegionTypeCounts",
    "RegionTypesPayload",
    "SegmentationOverlaysPayload",
    "SegmentationTriagePayload",
    "StratumTriage",
    "TriageLabel",
]
