"""Payloads de l'inférence : ``paired_inference`` et ``rank_analyses`` (couche 3).

Deux feuilles de l'union ``AnalysisPayload`` (``CONTRATS.md`` § 2.1 d, B4, B5) :

- ``paired_inference`` — une ligne par (vue, métrique, estimande, paire) : le Δ
  ponctuel (toujours publié, métrologique), et sa p, son p corrigé de Holm et son
  IC **quand une procédure validée s'applique** (SF). Sinon la ligne est
  « inférence non estimable », avec son motif. Les **familles** déclarées par la
  spec (m, n₀ requis, membres) sont publiées à côté : la composition de la famille
  décide de ce qu'un rejet peut être (D4).
- ``rank_analyses`` — les analyses de rangs par document (Wilcoxon par paire,
  Friedman et Nemenyi à partir de trois pipelines), **jamais** dans
  ``paired_inference`` (B5).

Aucun booléen « significatif » : un résultat est un nombre, et son ``status`` dit
sous quelle déclaration il a été obtenu.
"""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cinoc.domain.evaluation import Hypothesis, InferenceEstimand

#: ``confirmatory`` : la ligne appartient à une famille **déclarée avant
#: l'expérience** et sa procédure s'applique ; ``exploratory`` : procédure
#: validée appliquée hors famille (p non corrigée, jamais « significative »).
#: ``not_estimable`` : aucune procédure validée, ou ses conditions ne sont pas
#: remplies — le Δ ponctuel reste publié.
InferenceStatus = Literal["confirmatory", "exploratory", "not_estimable"]

#: Le motif d'une ligne ``not_estimable``.
#: - ``hypothesis_denominator`` : le dénominateur du micro dépend de la sortie
#:   (exactitudes, F1, MER, précisions…) : aucune procédure validée (B9c) ;
#: - ``no_macro`` : la métrique n'a pas de macro (son scalaire dépend de la sortie) ;
#: - ``empty_support`` : aucune unité commune aux deux pipelines ;
#: - ``zero_reference`` : Σ n_réf = 0, le Δ micro n'a pas de dénominateur ;
#: - ``not_in_view`` : un pipeline de la paire n'est pas vu par la vue.
NotEstimableReason = Literal[
    "hypothesis_denominator",
    "no_macro",
    "empty_support",
    "zero_reference",
    "not_in_view",
]

FamilyRole = Literal["primary", "secondary"]


class PairedInferenceRow(BaseModel):
    """Une comparaison appariée : Δ = A − B (A = premier de ``pair``)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    metric: str = Field(min_length=1, max_length=128)
    estimand: InferenceEstimand
    pair: tuple[str, str]
    #: Δ ponctuel sur le support apparié ; ``None`` quand l'une des deux valeurs
    #: n'est pas définie (aucun macro, dénominateur nul).
    delta: float | None = None
    status: InferenceStatus
    reason: NotEstimableReason | None = None
    #: p brute de SF (``None`` : non estimable).
    p: float | None = Field(default=None, ge=0, le=1)
    #: p corrigée de Holm sur la famille déclarée (``confirmatory`` seulement).
    p_holm: float | None = Field(default=None, ge=0, le=1)
    #: IC par inversion de SF, {δ : p(δ) > α} ; ``None`` = côté non borné (et
    #: pas d'IC du tout quand la ligne n'est pas estimable).
    ci_low: float | None = None
    ci_high: float | None = None
    #: L'unité de rééchantillonnage : le document, ou la grappe déclarée.
    unit: Literal["document", "cluster"]
    n_units: int = Field(ge=0)
    #: Unités à différence **non nulle**, #{u : r_u(0) ≠ 0} : la p minimale de SF
    #: vaut 2^(1 − n_nonzero) (C3), donc « aucun rejet possible » ssi 2^(1 −
    #: n_nonzero) > α/m. Une unité à n_d = 0 et e_d ≠ 0 compte. ``None`` : ligne non
    #: estimable (aucune procédure).
    n_nonzero: int | None = Field(default=None, ge=0)
    #: Diagnostic de levier (Σ r)² / Σ r², sur la quantité de **référence** commune
    #: à la paire (B9a) — descriptif, pas une condition de validité. ``None`` :
    #: la famille n'a pas de quantité de référence.
    n_eff_ref: float | None = Field(default=None, ge=0)
    family: FamilyRole | None = None
    #: Tirages de SF (``None`` : énumération exacte) et graine (``None`` idem).
    n_draws: int | None = Field(default=None, ge=1)
    seed: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _coherent(self) -> Self:
        estimable = self.status != "not_estimable"
        if estimable != (self.reason is None):
            raise ValueError("un motif va avec une ligne non estimable, et elle seule")
        if estimable != (self.p is not None):
            raise ValueError("une p va avec une ligne estimable, et elle seule")
        if (self.n_nonzero is not None) != estimable:
            raise ValueError("n_nonzero va avec une ligne estimable, et elle seule")
        if (self.p_holm is not None) != (self.status == "confirmatory"):
            raise ValueError("p corrigée : lignes confirmatoires seulement")
        if self.status == "confirmatory" and self.family is None:
            raise ValueError("une ligne confirmatoire appartient à une famille")
        if self.status == "exploratory" and self.family is not None:
            raise ValueError("une ligne exploratoire est hors famille")
        if not estimable and (self.ci_low is not None or self.ci_high is not None):
            raise ValueError("pas d'intervalle pour une ligne non estimable")
        if (self.n_draws is None) != (self.seed is None):
            raise ValueError("tirages et graine vont ensemble")
        if (
            self.ci_low is not None
            and self.ci_high is not None
            and self.ci_low > self.ci_high
        ):
            raise ValueError("borne basse au-dessus de la borne haute")
        return self


class InferenceFamily(BaseModel):
    """Une famille déclarée, avec sa taille et ce qu'un rejet y suppose.

    ``n0_required`` = ⌈1 + log₂(m/α)⌉ : le nombre d'unités informatives sous
    lequel **aucun rejet n'est possible** (SF a p ≥ 2^(1 − n), et Holm exige
    α/m). Il est connu avant l'expérience : la composition de la famille décide
    directement de ce qui est publiable (D4).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    role: FamilyRole
    m: int = Field(ge=1)
    n0_required: int = Field(ge=1)
    members: tuple[Hypothesis, ...]


class PairedInferencePayload(BaseModel):
    """L'inférence appariée d'une vue : ses lignes, et les familles du run.

    Les ``families`` sont celles de la **spec** entière (Holm porte sur la famille
    déclarée, toutes vues confondues) : chaque payload les redonne en entier, pour
    qu'une vue se lise seule.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["paired_inference"] = "paired_inference"
    alpha: float = Field(gt=0, lt=1)
    rows: tuple[PairedInferenceRow, ...]
    families: tuple[InferenceFamily, ...] = ()


RankTest = Literal["wilcoxon", "friedman"]
RankNotComputed = Literal["no_difference", "empty_support"]


class NemenyiPair(BaseModel):
    """p de Nemenyi d'une paire : P(max |R_a − R_b| ≥ l'écart observé) sous la
    permutation des rangs dans chaque document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    a: str = Field(min_length=1, max_length=128)
    b: str = Field(min_length=1, max_length=128)
    p: float = Field(ge=0, le=1)


class PipelineMeanRank(BaseModel):
    """Rang moyen d'un pipeline sur D^M_F (petit = valeur basse)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    mean_rank: float = Field(ge=1)


class RankAnalysisRow(BaseModel):
    """Une analyse de rangs : Wilcoxon (une paire) ou Friedman (k ≥ 3)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    metric: str = Field(min_length=1, max_length=128)
    test: RankTest
    pipelines: tuple[str, ...]
    #: ``None`` : « non calculé » — ``reason`` dit pourquoi.
    p: float | None = Field(default=None, ge=0, le=1)
    reason: RankNotComputed | None = None
    #: |D^M_AB| (Wilcoxon) ou |D^M_F| (Friedman).
    n_documents: int = Field(ge=0)
    #: Wilcoxon : les différences non nulles, dont dépend l'énumération.
    n_nonzero: int | None = Field(default=None, ge=0)
    n_draws: int | None = Field(default=None, ge=1)
    seed: int | None = Field(default=None, ge=0)
    #: Rang moyen de chaque pipeline sur ces documents (rangs dans chaque document).
    mean_ranks: tuple[PipelineMeanRank, ...] = ()
    #: Friedman : Nemenyi, une p par paire de pipelines (a avant b).
    pairwise: tuple[NemenyiPair, ...] = ()

    @model_validator(mode="after")
    def _coherent(self) -> Self:
        if (self.p is None) != (self.reason is not None):
            raise ValueError("une p, ou le motif de son absence")
        if (self.test == "wilcoxon") != (len(self.pipelines) == 2):
            raise ValueError("Wilcoxon : une paire ; Friedman : trois ou plus")
        if (self.test == "wilcoxon") != (self.n_nonzero is not None):
            raise ValueError("les différences non nulles sont celles du Wilcoxon")
        if self.test == "wilcoxon" and self.pairwise:
            raise ValueError("Nemenyi est celui d'un Friedman")
        if self.p is None and self.pairwise:
            raise ValueError("pas de Nemenyi sans Friedman calculé")
        if (self.n_draws is None) != (self.seed is None):
            raise ValueError("tirages et graine vont ensemble")
        return self


class RankAnalysesPayload(BaseModel):
    """Les analyses de rangs d'une vue (B5) : distinctes des tests du micro et du
    macro, publiées comme « analyse de rangs par document »."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["rank_analyses"] = "rank_analyses"
    rows: tuple[RankAnalysisRow, ...]


__all__ = [
    "FamilyRole",
    "InferenceFamily",
    "InferenceStatus",
    "NemenyiPair",
    "NotEstimableReason",
    "PairedInferencePayload",
    "PairedInferenceRow",
    "PipelineMeanRank",
    "RankAnalysesPayload",
    "RankAnalysisRow",
    "RankNotComputed",
    "RankTest",
]
