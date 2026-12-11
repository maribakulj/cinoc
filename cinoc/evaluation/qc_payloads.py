"""Les payloads de la segmentation : contrôle qualité (QC segmentation Q5c, Q8,
Q9b ; D-326 à D-330) et mise en page dessinée page par page (D-400) — couche 3.

Sortis de ``analysis`` (budget de fichier) : ``analysis.AnalysisPayload`` les
réunit dans l'union des payloads ; leurs producteurs (``region_types``,
``region_attribution``, ``triage``, ``overlays``, ``layout_views``) et leurs
lecteurs (rapport, exports) les importent d'ici.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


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


class OutlineGroup(BaseModel):
    """Un groupe de l'ordre de lecture (un article, une colonne…) : ses membres
    sont des indices de régions du calque ou des groupes. ``ordered`` : le groupe
    ordonne ses membres (PAGE ``OrderedGroup``) ; sinon il les réunit sans ordre."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ordered: bool
    members: tuple[int | OutlineGroup, ...] = ()


class LayoutLayerView(BaseModel):
    """Une mise en page dessinée sur sa page (D-400) : la vérité terrain
    (``name`` = ``truth``) ou la sortie d'un pipeline.

    Une entrée par région **localisée** appariable, dans l'ordre déclaré :
    ``boxes`` ``(x0, y0, x1, y1)`` dans un repère de largeur 1000 et de hauteur
    ``height`` (les proportions de la page) ; ``categories`` : le type déclaré,
    ramené au vocabulaire commun (``evaluation.region_types``). Pour une sortie :
    ``status``, un caractère par région — ``a`` appariée, ``f`` fusionne plusieurs
    régions de la VT, ``d`` fragment d'une région découpée, ``c`` et ``t`` les
    mêmes quand la fusion ou le découpage est admissible (D-402 : paragraphes qui
    se suivent, coupe horizontale), ``i`` imprécise (sans paire, sur la VT), ``e``
    en trop (sans paire, hors de la VT pour plus de moitié) ; ``pairs`` : l'indice
    de la région de la VT appariée, ou −1 ; ``truth_status`` : un caractère par
    région de la VT, vue par ce pipeline — ``a``, ``f`` fusionnée, ``d`` découpée,
    ``c`` et ``t`` les mêmes, admissibles, ``i`` imprécise (sans paire, couverte),
    ``m`` manquée (moins de la moitié de son aire couverte). ``excerpts`` : le
    début du texte de chaque région (la VT ; les sorties, dans une page sans VT).
    ``outline`` : l'ordre de lecture et ses groupes, sur les indices (une région que
    l'ordre ne nomme pas est dans le groupe non ordonné final). ``typed`` : au moins
    une région a un type de zone de texte (``layout_views.TEXT_TYPES``) — la sortie
    fait de l'OLR.
    ``truncated`` : au-delà du plafond, les régions suivantes sont omises."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    height: int = Field(ge=1)
    boxes: tuple[tuple[int, int, int, int], ...] = ()
    categories: tuple[str, ...] = ()
    status: str = Field(default="", pattern=r"^[afdctie]*$")
    pairs: tuple[int, ...] = ()
    truth_status: str = Field(default="", pattern=r"^[afdctim]*$")
    excerpts: tuple[str, ...] = ()
    outline: tuple[int | OutlineGroup, ...] = ()
    typed: bool = False
    truncated: bool = False

    @model_validator(mode="after")
    def _aligned(self) -> LayoutLayerView:
        n = len(self.boxes)
        for name, column in (
            ("categories", self.categories),
            ("status", self.status),
            ("pairs", self.pairs),
            ("excerpts", self.excerpts),
        ):
            if column and len(column) != n:
                raise ValueError(f"{name} : {len(column)} valeurs pour {n} régions")
        return self


class LayoutPageView(BaseModel):
    """Une page et ses calques : la vérité terrain d'abord, puis un calque par
    pipeline (ordre des noms). Sans vérité terrain (``cinoc inspect``, D-410) : les
    découpages montrés, dans l'ordre demandé, sans statut."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=256)
    layers: tuple[LayoutLayerView, ...] = ()


class TypeAgreement(BaseModel):
    """Les paires de la bijection d'un pipeline dont la région de la VT est du
    type ``truth`` et celle de la sortie du type ``output`` (vocabulaire commun),
    sur tout le corpus."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    truth: str = Field(min_length=1, max_length=64)
    output: str = Field(min_length=1, max_length=64)
    count: int = Field(ge=1)


class LayoutViewsPayload(BaseModel):
    """La mise en page dessinée page par page (``evaluation.layout_views``,
    D-400) : ``pages``, au plus ``LAYOUT_VIEW_PAGES`` pages ; ``omitted`` : les
    pages mesurées qui n'y sont pas ; ``types`` : la typologie des paires, sur
    toutes les pages."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["layout_views"] = "layout_views"
    pages: tuple[LayoutPageView, ...] = ()
    omitted: int = Field(default=0, ge=0)
    types: tuple[TypeAgreement, ...] = ()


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
    "LayoutLayerView",
    "LayoutPageView",
    "LayoutViewsPayload",
    "OutlineGroup",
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
    "TypeAgreement",
]
