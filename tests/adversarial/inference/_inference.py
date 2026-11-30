"""Outillage de la tranche I (inférence conditionnelle, ``CONTRATS.md`` § 2.1 d).

Un seul endroit où l'on renomme. Rien ici ne calcule ce que les tests vérifient
avec Cinoc : les **oracles** (énumération exhaustive des échanges de signe,
énumération des permutations de rangs sur ``Fraction``, Holm écrit à la main,
Clopper-Pearson, scipy) n'appellent pas ``cinoc.evaluation``.

**Ce que le contrat fixe** (§ 2.1 d et son bloc « Précisions (tranche I, 30/11) »,
§ 3 A3 A5 A8 A9 A10, § 6.1 B2 B4 B5 B9) et que les tests lisent par son nom :

- ``EvaluationSpec.hypotheses`` = ``InferenceFamilies(primary, secondary, seed)``,
  ``Hypothesis(view, metric, estimand, pair)`` ; Δ = A − B (A = premier de la
  paire) ; deux familles, chacune corrigée par Holm ;
- payload ``paired_inference``, une ligne par (vue, métrique, estimande, paire) :
  ``delta``, ``status`` ∈ {confirmatory, exploratory, not_estimable}, ``reason``,
  ``p``, ``p_holm``, ``ci_low``, ``ci_high``, ``unit``, ``n_units``,
  ``n_informative``, ``n_eff_ref``, ``family``, ``n_draws``, ``seed`` ; son champ
  ``families`` : ``role``, ``m``, ``n0_required``, ``members`` ;
- payload ``rank_analyses`` (B5), jamais ``paired_inference`` ;
- IC = inversion {δ : p(δ) > α} ; tirages : B = max(9 999, ⌈m/α⌉ − 1),
  ``PCG64(seed)`` sur les unités triées par id, p = (k + 1)/(B + 1) ; Friedman
  jamais χ² ; Wilcoxon : ``zero_method="wilcox"``, énumération si
  2^n_nonnulles ≤ 2^16, sinon ``PermutationMethod(n_resamples=B,
  random_state=seed)`` ; ``MIN_SUPPORT`` supprimé.

**Ce que le contrat ne nomme toujours pas**, centralisé ici (**une question par
point, remontée dans le rapport**) : le conteneur des lignes dans le payload
(``paired_inference`` est parcouru en profondeur : un nœud qui porte ``estimand``
et ``pair`` est une ligne), les champs des lignes de ``rank_analyses`` (``test``,
``pipelines``, ``p``, ``reason``, ``n_documents``, ``n_nonzero``, ``n_draws``,
``seed``, ``pairwise`` de ``{a, b, p}``), le module de ``InferenceFamilies`` (la
déclaration passe par des dictionnaires validés par ``EvaluationSpec``), le tirage
exact des signes (``tirages_signes``).
"""

from __future__ import annotations

import itertools
import math
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from hypothesis import Phase, settings
from pydantic import ValidationError
from scipy import stats

from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef
from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
from cinoc.domain.pipeline import PipelineSpec, PipelineStep
from cinoc.domain.run import RunManifest
from cinoc.domain.usage import ResourceUsage
from cinoc.evaluation.result import RunResult
from cinoc.evaluation.runner import evaluate_run
from tests.adversarial._contrat import ContratNonImplemente
from tests.adversarial._hypothese import DETERMINISTE
from tests.adversarial.metriques_stats.ms_support import (
    FIXED,
    Bench,
    entities_json,
    letters,
    registry,
    substitute,
)
from tests.unit_support import unit_usage

ALPHA = 0.05
#: Propriétés qui montent un vrai run par exemple : déterministes (profil du
#: dossier), sans phase de réduction (un rouge se rejoue sans relancer des
#: dizaines de runs).
PROFIL_RUN = settings(DETERMINISTE, phases=(Phase.generate,))
#: SF énumère ses échanges jusqu'à 2^16 unités (§ 2.1 d).
SEUIL_ENUMERATION = 16

MOT_BOOTSTRAP = re.compile(
    r"(?i)bootstrap|percentile|studentis|studentiz|\bba\b|\bps\b"
)
#: Les deux estimandes de SF.
MM = ("micro", "macro")
#: B des tirages : max(9 999, ⌈m/α⌉ − 1) (§ 2.1 d, Précisions).
B_MIN = 9_999


# --------------------------------------------------------------------------
# Un banc à grappes, à hypothèses déclarées et à ordre de documents libre
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Doc:
    """Un document : longueur de référence ``n`` et, par pipeline, le nombre
    d'erreurs (substitutions ; insertions si ``n == 0`` ; ``None`` = unité en
    échec)."""

    id: str
    n: int
    err: Mapping[str, int | None]
    cluster: str | None = None


@dataclass(frozen=True)
class Hyp:
    """Une hypothèse déclarée : (vue, métrique, estimande, paire de pipelines)."""

    metric: str
    estimand: str
    a: str
    b: str
    view: str = "v"
    role: str = "principal"


@dataclass
class Banc(Bench):
    """``Bench`` + grappes (``DocumentRef.cluster``), population cible déclarée,
    hypothèses déclarées dans la spec."""

    clusters: dict[str, str] = field(default_factory=dict)

    def document(self, doc_id: str, gt: str, cluster: str | None = None) -> None:
        super().document(doc_id, gt)
        if cluster is not None:
            ref = self.documents[-1]
            self.documents[-1] = DocumentRef(
                id=ref.id, ground_truths=ref.ground_truths, cluster=cluster
            )

    def executer(
        self,
        view: EvaluationView,
        *,
        hypotheses: Sequence[Hyp] | None = None,
        tout_declarer: Sequence[str] | None = None,
        graine: int = 0,
        analyses: object = "toutes",
        failure_policy: str = "exclude",
    ) -> RunResult:
        """``Bench.run`` (mêmes unités, même manifeste) avec, en plus, les
        hypothèses déclarées dans la spec et le corpus à grappes."""
        usage = [
            unit_usage(
                d,
                p,
                steps=("step",),
                outcome="failed",
                reason="engine",
                message="panne simulée",
            )
            for p, d in self.failed
        ]
        for p, by_doc in self.outputs.items():
            usage += [
                unit_usage(
                    d,
                    p,
                    ResourceUsage(duration_seconds=1.0),
                    steps=("step",),
                    outcome="ok",
                )
                for d in by_doc
            ]
        manifest = RunManifest(
            run_id="r",
            corpus_name="c",
            n_documents=len(self.documents),
            pipeline_specs=tuple(
                PipelineSpec(
                    name=p,
                    initial_inputs=(ArtifactType.IMAGE,),
                    steps=(
                        PipelineStep(
                            id="step",
                            kind="ocr",
                            adapter_name="bench",
                            input_types=(ArtifactType.IMAGE,),
                            output_types=tuple(sorted(view.candidate_types)),
                        ),
                    ),
                )
                for p in self.pipelines
            ),
            failure_policy=failure_policy,  # type: ignore[arg-type]
            code_version="1.0",
            started_at=FIXED,
            completed_at=FIXED,
        )
        grappes = any(d.cluster is not None for d in self.documents)
        corpus = (
            CorpusSpec(
                name="c",
                documents=tuple(self.documents),
                target_population="pages de la collection",
                cluster_weighting="cluster",
            )
            if grappes
            else CorpusSpec(name="c", documents=tuple(self.documents))
        )
        if tout_declarer:
            hypotheses = toutes_les_paires(self, view, tout_declarer)
        declaration = declarer(hypotheses, graine) if hypotheses else {}
        return evaluate_run(
            corpus=corpus,
            evaluation=EvaluationSpec(
                views=(view,),
                analyses=analyses,  # type: ignore[arg-type]
                failure_policy=failure_policy,  # type: ignore[arg-type]
                **declaration,
            ),
            pipeline_outputs=self.outputs,  # type: ignore[arg-type]
            registry=registry(),
            manifest=manifest,
            usage=tuple(usage),
        )


def monter(
    racine: Path,
    docs: Sequence[Doc],
    pipelines: Sequence[str],
    *,
    ordre_spec: Sequence[int] | None = None,
) -> Banc:
    """Un banc de documents texte ; ``ordre_spec`` permute l'ordre **de la
    spec** (A10) sans changer ni les ids ni les sorties."""
    racine.mkdir(parents=True, exist_ok=True)
    banc = Banc(racine)
    ordre = list(range(len(docs))) if ordre_spec is None else list(ordre_spec)
    for i in ordre:
        doc = docs[i]
        ref = letters(doc.n, seed=i) if doc.n else ""
        banc.document(doc.id, ref, doc.cluster)
        for p in pipelines:
            k = doc.err[p]
            if k is None:
                banc.fail(p, doc.id)
            elif doc.n:
                banc.output(p, doc.id, substitute(ref, k))
            else:
                banc.output(p, doc.id, "0" * k)
    return banc


def doc_texte(i: int, n: int, **erreurs: int | None) -> Doc:
    """``Doc`` d'id ``d{i:02d}`` ; ``erreurs`` : ``A=3, B=1``."""
    return Doc(id=f"d{i:02d}", n=n, err=dict(erreurs))


def jeu_cer(graine: int, n: int, *, ecart: float = 0.04) -> list[Doc]:
    """``n`` documents de 30 à 150 caractères ; A un peu pire que B (binomiales,
    taux 0,06 + ``ecart`` contre 0,06)."""
    rng = np.random.default_rng(graine)
    docs = []
    for i in range(n):
        longueur = int(rng.integers(30, 150))
        docs.append(
            doc_texte(
                i,
                longueur,
                A=int(rng.binomial(longueur, 0.06 + ecart)),
                B=int(rng.binomial(longueur, 0.06)),
            )
        )
    return docs


def vue_texte(*metriques: str) -> EvaluationView:
    return EvaluationView(
        name="v",
        candidate_types=frozenset({ArtifactType.RAW_TEXT}),
        metric_names=tuple(metriques),
    )


def vue_entites(*metriques: str) -> EvaluationView:
    return EvaluationView(
        name="v",
        candidate_types=frozenset({ArtifactType.ENTITIES}),
        metric_names=tuple(metriques),
    )


@dataclass(frozen=True)
class DocNer:
    """Un document d'entités : ``n_ref`` entités de référence ; par pipeline,
    ``(tp, fp)`` : ``tp`` entités de la référence retrouvées, ``fp`` inventées
    (donc fn = n_ref − tp ; tp + fn = n_ref, comme dans ``d1_d3_options``)."""

    id: str
    n_ref: int
    sorties: Mapping[str, tuple[int, int]]


def monter_ner(racine: Path, docs: Sequence[DocNer], pipelines: Sequence[str]) -> Banc:
    """Un banc d'entités : référence = ``n_ref`` empans PER disjoints ; une
    hypothèse = ses ``tp`` premiers empans + ``fp`` empans LOC disjoints de la
    référence (aucune ambiguïté d'appariement)."""
    racine.mkdir(parents=True, exist_ok=True)
    banc = Banc(racine, gt_type=ArtifactType.ENTITIES)
    for doc in docs:
        plus_fp = max((fp for _, fp in doc.sorties.values()), default=0)
        debut_fp = 10 * doc.n_ref + 10
        texte = "x" * (debut_fp + 8 * plus_fp + 10)
        reference = [("PER", 10 * k, 10 * k + 6) for k in range(doc.n_ref)]
        banc.document(doc.id, entities_json(texte, reference))
        for p in pipelines:
            tp, fp = doc.sorties[p]
            inventes = [
                ("LOC", debut_fp + 8 * j, debut_fp + 8 * j + 6) for j in range(fp)
            ]
            banc.output(p, doc.id, entities_json(texte, [*reference[:tp], *inventes]))
    return banc


# --------------------------------------------------------------------------
# Déclarer une famille (§ 2.1 d, Précisions : EvaluationSpec.hypotheses)
# --------------------------------------------------------------------------


def declarer(hypotheses: Sequence[Hyp], graine: int = 0) -> dict[str, Any]:
    """``{"hypotheses": InferenceFamilies(primary, secondary, seed)}`` sous forme
    de dictionnaires validés par ``EvaluationSpec`` (le module de
    ``InferenceFamilies`` n'est pas fixé par le contrat)."""
    if "hypotheses" not in EvaluationSpec.model_fields:
        raise ContratNonImplemente(
            "EvaluationSpec.hypotheses absent (CONTRATS.md § 2.1 d, Précisions "
            "tranche I : InferenceFamilies(primary, secondary, seed)) ; champs : "
            f"{sorted(EvaluationSpec.model_fields)}"
        )

    def entree(h: Hyp) -> dict[str, Any]:
        return {
            "view": h.view,
            "metric": h.metric,
            "estimand": h.estimand,
            "pair": (h.a, h.b),
        }

    famille = {
        "primary": tuple(entree(h) for h in hypotheses if h.role == "principal"),
        "secondary": tuple(entree(h) for h in hypotheses if h.role != "principal"),
        "seed": graine,
    }
    try:
        EvaluationSpec(hypotheses=famille)  # type: ignore[arg-type]
    except ValidationError as exc:
        raise ContratNonImplemente(
            "EvaluationSpec.hypotheses refuse InferenceFamilies(primary, "
            f"secondary, seed) / Hypothesis(view, metric, estimand, pair) : {exc}"
        ) from None
    return {"hypotheses": famille}


def toutes_les_paires(
    banc: Banc, vue: EvaluationView, estimandes: Sequence[str]
) -> list[Hyp]:
    """Une hypothèse principale par (métrique de la vue, estimande, paire de
    pipelines du banc, le premier du banc étant A)."""
    return [
        Hyp(metric=m, estimand=e, a=a, b=b, view=vue.name)
        for m in vue.metric_names
        for e in estimandes
        for a, b in itertools.combinations(banc.pipelines, 2)
    ]


# --------------------------------------------------------------------------
# Lire ce que le RunResult publie
# --------------------------------------------------------------------------

Source = RunResult | Mapping[str, Any]


def charges(source: Source) -> list[tuple[str, dict[str, Any]]]:
    """``(vue, payload)`` de chaque analyse d'un ``RunResult`` ou de son JSON
    relu (une campagne commitée)."""
    if isinstance(source, Mapping):
        return [(a["view"], dict(a["payload"])) for a in source["analyses"]]
    return [(a.view, a.payload.model_dump(mode="python")) for a in source.analyses]


def _dicts(noeud: Any) -> Iterator[Mapping[str, Any]]:
    if isinstance(noeud, Mapping):
        yield noeud
        for valeur in noeud.values():
            yield from _dicts(valeur)
    elif isinstance(noeud, (list, tuple)):
        for valeur in noeud:
            yield from _dicts(valeur)


@dataclass(frozen=True)
class Ligne:
    """Une ligne de ``paired_inference`` (ou de ``rank_analyses``) : les champs
    sont lus par leur nom ; un champ absent échoue avec ``ContratNonImplemente``."""

    vue: str
    genre: str
    noeud: Mapping[str, Any]

    def champ(self, nom: str) -> Any:
        if nom not in self.noeud:
            raise ContratNonImplemente(
                f"ligne {self.genre!r} sans champ {nom!r} (CONTRATS.md § 2.1 d, "
                f"Précisions tranche I) ; champs : {sorted(self.noeud)}"
            )
        return self.noeud[nom]

    # --- paired_inference ---------------------------------------------
    def p(self) -> float | None:
        v = self.champ("p")
        return None if v is None else float(v)

    def p_holm(self) -> float | None:
        v = self.champ("p_holm")
        return None if v is None else float(v)

    def delta(self) -> float:
        return float(self.champ("delta"))

    def statut(self) -> str:
        return str(self.champ("status"))

    def motif(self) -> str:
        return str(self.champ("reason") or "")

    def confirmatoire(self) -> bool:
        return self.statut() == "confirmatory"

    def exploratoire(self) -> bool:
        return self.statut() == "exploratory"

    def non_estimable(self) -> bool:
        return self.statut() == "not_estimable"

    def rejetee(self) -> bool:
        """Confirmée **et** p corrigée sous α (le statut ``confirmatory`` dit
        seulement que la ligne est dans la famille déclarée)."""
        p = self.p_holm()
        return self.confirmatoire() and p is not None and p < ALPHA

    def ic(self) -> tuple[float, float] | None:
        """``(bas, haut)`` ; ``None`` si SF ne s'applique pas ; ``±inf`` pour un
        côté non borné (``None`` dans la ligne)."""
        bas, haut = self.champ("ci_low"), self.champ("ci_high")
        if self.non_estimable():
            return None
        return (
            -math.inf if bas is None else float(bas),
            math.inf if haut is None else float(haut),
        )

    def ic_non_borne(self) -> bool:
        ic = self.ic()
        return ic is not None and not all(math.isfinite(x) for x in ic)

    def unite(self) -> str:
        return str(self.champ("unit"))

    def n_units(self) -> int:
        return int(self.champ("n_units"))

    def n_informative(self) -> int:
        return int(self.champ("n_informative"))

    def n_eff_ref(self) -> float:
        return float(self.champ("n_eff_ref"))

    def famille(self) -> str | None:
        v = self.champ("family")
        return None if v is None else str(v)

    def n_draws(self) -> int | None:
        v = self.champ("n_draws")
        return None if v is None else int(v)

    def graine(self) -> int | None:
        v = self.champ("seed")
        return None if v is None else int(v)

    # --- rank_analyses ------------------------------------------------
    def test(self) -> str:
        return str(self.champ("test"))

    def n_documents(self) -> int:
        return int(self.champ("n_documents"))

    def n_nonzero(self) -> int:
        return int(self.champ("n_nonzero"))

    def pairwise(self, a: str, b: str) -> float | None:
        for entree in self.champ("pairwise"):
            if {entree["a"], entree["b"]} == {a, b}:
                v = entree["p"]
                return None if v is None else float(v)
        raise ContratNonImplemente(f"Nemenyi : paire ({a}, {b}) absente de pairwise")


def _lignes(source: Source, genre: str, vue: str, metrique: str) -> list[Ligne]:
    trouvees: list[Ligne] = []
    for vue_analyse, brut in charges(source):
        if brut.get("kind") != genre or vue_analyse != vue:
            continue
        for noeud in _dicts(brut):
            sf = genre == "paired_inference" and {"estimand", "pair"} <= set(noeud)
            rang = genre == "rank_analyses" and "test" in noeud
            if (sf or rang) and noeud.get("metric", brut.get("metric")) == metrique:
                trouvees.append(Ligne(vue_analyse, genre, noeud))
    return trouvees


def genres_publies(source: Source) -> list[str]:
    return sorted({str(b.get("kind")) for _, b in charges(source)})


def enregistrement(
    resultat: Source, vue: str, metrique: str, estimande: str, a: str, b: str
) -> Ligne:
    """La ligne de ``paired_inference`` de (vue, métrique, estimande, paire
    ordonnée (a, b) : a est A, Δ = A − B)."""
    candidates = [
        ligne
        for ligne in _lignes(resultat, "paired_inference", vue, metrique)
        if ligne.noeud["estimand"] == estimande and tuple(ligne.noeud["pair"]) == (a, b)
    ]
    if not candidates:
        raise ContratNonImplemente(
            f"aucune ligne paired_inference ({vue!r}, {metrique!r}, {estimande!r}, "
            f"({a!r}, {b!r})) dans le RunResult (CONTRATS.md § 2.1 d, Précisions "
            f"tranche I) ; payloads d'analyse : {genres_publies(resultat)}"
        )
    return candidates[0]


def lignes_publiees(resultat: Source, vue: str, metrique: str) -> list[Ligne]:
    """Toutes les lignes de ``paired_inference`` de (vue, métrique)."""
    return _lignes(resultat, "paired_inference", vue, metrique)


def toutes_les_lignes(resultat: Source) -> list[Ligne]:
    """Toutes les lignes de ``paired_inference`` du résultat (toutes vues et
    métriques) ; ``ContratNonImplemente`` si le payload est absent."""
    lignes = [
        Ligne(vue, "paired_inference", noeud)
        for vue, brut in charges(resultat)
        if brut.get("kind") == "paired_inference"
        for noeud in _dicts(brut)
        if {"estimand", "pair"} <= set(noeud)
    ]
    if not lignes:
        raise ContratNonImplemente(
            "aucune ligne paired_inference (CONTRATS.md § 2.1 d, Précisions "
            f"tranche I) ; payloads d'analyse : {genres_publies(resultat)}"
        )
    return lignes


def famille_publiee(resultat: Source, role: str = "primary") -> tuple[int, int]:
    """``(m, n0_required)`` de la famille ``role`` (champ ``families`` du payload
    ``paired_inference``)."""
    for _vue, brut in charges(resultat):
        if brut.get("kind") != "paired_inference":
            continue
        for entree in brut.get("families", ()):
            if entree["role"] == role:
                return int(entree["m"]), int(entree["n0_required"])
    raise ContratNonImplemente(
        f"aucune famille {role!r} publiée dans paired_inference.families "
        "(CONTRATS.md § 2.1 d : role, m, n0_required, members) ; payloads : "
        f"{genres_publies(resultat)}"
    )


def membres_publies(resultat: Source, role: str) -> list[Any]:
    for _vue, brut in charges(resultat):
        if brut.get("kind") == "paired_inference":
            for entree in brut.get("families", ()):
                if entree["role"] == role:
                    return list(entree["members"])
    raise ContratNonImplemente(f"famille {role!r} absente de paired_inference")


def analyse_de_rangs(
    resultat: Source, vue: str, metrique: str, pipelines: Sequence[str]
) -> Ligne:
    """L'analyse de rangs de ``pipelines`` dans le payload ``rank_analyses`` : un
    Wilcoxon pour une paire, un Friedman pour k ≥ 3 (§ 2.1 d, B5)."""
    voulu = frozenset(pipelines)
    candidates = [
        ligne
        for ligne in _lignes(resultat, "rank_analyses", vue, metrique)
        if frozenset(ligne.noeud.get("pipelines", ())) == voulu
    ]
    if not candidates:
        raise ContratNonImplemente(
            f"aucune analyse rank_analyses pour {sorted(voulu)} ({vue!r}, "
            f"{metrique!r}) (CONTRATS.md § 2.1 d, B5, A5) ; payloads d'analyse : "
            f"{genres_publies(resultat)}"
        )
    return candidates[0]


def rangs_publies(resultat: Source, vue: str, metrique: str) -> set[str]:
    """Les noms de test présents dans ``rank_analyses`` pour (vue, métrique)."""
    lignes = _lignes(resultat, "rank_analyses", vue, metrique)
    if not lignes:
        raise ContratNonImplemente(
            f"aucune ligne rank_analyses ({vue!r}, {metrique!r}) (CONTRATS.md "
            f"§ 2.1 d, B5) ; payloads d'analyse : {genres_publies(resultat)}"
        )
    return {ligne.test() for ligne in lignes}


def intervalles_marginaux(resultat: Source) -> list[Mapping[str, Any]]:
    """Les intervalles **par pipeline** publiés (``pipeline``, ``lower``,
    ``upper``) : aucune procédure d'IC marginal n'est validée en 1.0 (§ 6.3 R4)."""
    return [
        noeud
        for _vue, brut in charges(resultat)
        for noeud in _dicts(brut)
        if {"pipeline", "lower", "upper"} <= set(noeud)
    ]


def noms_de_procedure(resultat: Source) -> list[str]:
    """Les valeurs des champs ``method`` / ``procedure`` / ``test`` /
    ``estimator`` de tous les payloads."""
    return [
        str(noeud[cle])
        for _vue, brut in charges(resultat)
        for noeud in _dicts(brut)
        for cle in ("method", "procedure", "test", "estimator")
        if cle in noeud
    ]


# --------------------------------------------------------------------------
# Oracles (aucun n'appelle Cinoc)
# --------------------------------------------------------------------------


@cache
def signes(n: int) -> np.ndarray:
    """Les 2^n vecteurs de signes ±1 (énumération exhaustive des échanges)."""
    return 1 - 2 * ((np.arange(2**n)[:, None] >> np.arange(n)) & 1)


def p_sf(r: Sequence[float]) -> float:
    """p de changement de signe exact sur le vecteur ``r`` : l'énumération des
    2^n échanges, p = min(1, 2·min(P(T ≥ obs), P(T ≤ obs)))."""
    vecteur = np.asarray(r, dtype=float)
    nulle = signes(len(vecteur)) @ vecteur
    obs = vecteur.sum()
    tol = 1e-9 * max(1.0, float(np.abs(vecteur).sum()))
    return min(1.0, 2.0 * min(np.mean(nulle >= obs - tol), np.mean(nulle <= obs + tol)))


def ic_sf(
    e: Sequence[float], n: Sequence[float], alpha: float = ALPHA
) -> tuple[float, float]:
    """IC par inversion de SF : {δ : p(δ) > α}, avec r_d(δ) = e_d − δ·n_d.

    Les seuls δ où p change sont δ_J = Σ_J e / Σ_J n (J partie des unités) :
    on évalue p aux δ_J, entre eux et au-delà ; l'ensemble accepté est d'un
    seul tenant (monotonie, revue § 7.1) et ses bornes sont des δ_J.
    """
    ev = np.asarray(e, dtype=float)
    nv = np.asarray(n, dtype=float)
    appartient = (1 - signes(len(ev))) // 2
    somme_e, somme_n = appartient @ ev, appartient @ nv
    points = np.unique(np.round(somme_e[somme_n > 0] / somme_n[somme_n > 0], 11))
    if len(points) == 0:
        return (-math.inf, math.inf) if p_sf(ev) > alpha else (math.nan, math.nan)
    regions: list[tuple[float, float, float]] = [
        (-math.inf, float(points[0]), float(points[0]) - 1.0)
    ]
    for gauche, droite in itertools.pairwise(points):
        regions.append((float(gauche), float(gauche), float(gauche)))
        regions.append((float(gauche), float(droite), float((gauche + droite) / 2)))
    regions.append((float(points[-1]), float(points[-1]), float(points[-1])))
    regions.append((float(points[-1]), math.inf, float(points[-1]) + 1.0))
    acceptees = [(bas, haut) for bas, haut, x in regions if p_sf(ev - x * nv) > alpha]
    return (min(b for b, _ in acceptees), max(h for _, h in acceptees))


def _sommes_signees(poids: np.ndarray) -> np.ndarray:
    somme = np.zeros(1)
    for w in poids:
        somme = np.concatenate([somme + w, somme - w])
    return somme


def p_sf_grand_n(r: Sequence[float]) -> float:
    """p de changement de signe **exacte** pour n assez grand pour ne pas tenir
    dans ``signes`` (n ≈ 37) : rencontre au milieu (deux moitiés triées), p =
    P(|T| ≥ |obs|), identique à ``p_sf`` par symétrie de la loi nulle."""
    r = np.asarray(r, dtype=float)
    obs = abs(float(r.sum()))
    seuil = obs - 1e-9 * max(1.0, float(np.abs(r).sum()))
    moitie = len(r) // 2
    gauche = _sommes_signees(r[:moitie])
    droite = np.sort(_sommes_signees(r[moitie:]))
    if seuil <= 0:
        return 1.0
    haut = len(droite) - np.searchsorted(droite, seuil - gauche, side="left")
    bas = np.searchsorted(droite, -seuil - gauche, side="right")
    return float((haut.sum() + bas.sum()) / (len(gauche) * len(droite)))


def p_sf_entiers(e: Sequence[int]) -> Fraction:
    """p de changement de signe exacte sur des poids **entiers** : la loi de
    Σ ε_d·e_d par programmation dynamique, en ``Fraction`` (aucun flottant)."""
    loi: dict[int, int] = {0: 1}
    for w in e:
        nouvelle: dict[int, int] = {}
        for somme, compte in loi.items():
            nouvelle[somme + w] = nouvelle.get(somme + w, 0) + compte
            nouvelle[somme - w] = nouvelle.get(somme - w, 0) + compte
        loi = nouvelle
    obs = abs(sum(e))
    return Fraction(sum(c for s, c in loi.items() if abs(s) >= obs), 2 ** len(e))


def tirages_signes(n: int, graine: int, b: int) -> np.ndarray:
    """Les B vecteurs de signes de SF en tirages : ``Generator(PCG64(graine))``,
    ``integers(0, 2, (B, n))``, signe = 1 − 2·bit. **Convention du test** : le
    contrat nomme le générateur et la graine, pas l'appel de tirage (question
    remontée)."""
    rng = np.random.Generator(np.random.PCG64(graine))
    return 1 - 2 * rng.integers(0, 2, size=(b, n))


def p_tirages(r: Sequence[float], graine: int, b: int = B_MIN) -> float:
    """p = (k + 1)/(B + 1), k = nombre de tirages avec |T*| ≥ |T|, sur les unités
    **dans l'ordre donné** (``r`` est déjà trié par id d'unité)."""
    vecteur = np.asarray(r, dtype=float)
    nulle = np.abs(tirages_signes(len(vecteur), graine, b) @ vecteur)
    tol = 1e-9 * max(1.0, float(np.abs(vecteur).sum()))
    k = int(np.sum(nulle >= abs(vecteur.sum()) - tol))
    return (k + 1) / (b + 1)


def nemenyi_exact(lignes: Sequence[Sequence[Fraction]]) -> dict[tuple[int, int], float]:
    """p de Nemenyi par permutation du maximum : pour chaque paire de colonnes
    (a, b), P(max_{a'<b'} |R_a' − R_b'| ≥ |R_a − R_b|) sur les permutations des
    rangs dans chaque bloc (énumération exhaustive)."""
    rangs_blocs = [rangs_moyens(list(ligne)) for ligne in lignes]
    k = len(lignes[0])
    paires = list(itertools.combinations(range(k), 2))

    def ecarts(choix: Sequence[Sequence[Fraction]]) -> dict[tuple[int, int], Fraction]:
        somme = [sum(c[j] for c in choix) for j in range(k)]
        return {(a, b): abs(somme[a] - somme[b]) for a, b in paires}

    observe = ecarts(rangs_blocs)
    permutations = [list(set(itertools.permutations(r))) for r in rangs_blocs]
    total = 0
    queue = dict.fromkeys(paires, 0)
    for choix in itertools.product(*permutations):
        total += 1
        maximum = max(ecarts(choix).values())
        for paire in paires:
            if maximum >= observe[paire]:
                queue[paire] += 1
    return {paire: queue[paire] / total for paire in paires}


def holm(ps: Sequence[float]) -> list[float]:
    """Holm écrit à la main : p̃₍ᵢ₎ = max_{j ≤ i} min(1, (m − j + 1)·p₍ⱼ₎)."""
    m = len(ps)
    ordre = sorted(range(m), key=lambda i: ps[i])
    ajustees = [0.0] * m
    courant = 0.0
    for rang, i in enumerate(ordre):
        courant = max(courant, min(1.0, (m - rang) * ps[i]))
        ajustees[i] = courant
    return ajustees


def n0_requis(m: int, alpha: float = ALPHA) -> int:
    """⌈1 + log₂(m/α)⌉ (§ 2.1 d)."""
    return math.ceil(1 + math.log2(m / alpha))


def kish(valeurs: Sequence[float]) -> float:
    """n_eff_réf = (Σ r_d)² / Σ r_d² (B9a)."""
    v = np.asarray(valeurs, dtype=float)
    return float(v.sum() ** 2 / (v**2).sum())


def rangs_moyens(valeurs: Sequence[Fraction]) -> list[Fraction]:
    """Rangs moyens (ex æquo exacts) de ``valeurs``, sur ``Fraction``."""
    ordre = sorted(range(len(valeurs)), key=lambda i: valeurs[i])
    rangs = [Fraction(0)] * len(valeurs)
    debut = 0
    while debut < len(ordre):
        fin = debut
        while fin + 1 < len(ordre) and valeurs[ordre[fin + 1]] == valeurs[ordre[debut]]:
            fin += 1
        moyen = Fraction(debut + 1 + fin + 1, 2)
        for position in range(debut, fin + 1):
            rangs[ordre[position]] = moyen
        debut = fin + 1
    return rangs


def wilcoxon_exact(differences: Sequence[Fraction]) -> float | None:
    """Wilcoxon signé-rangs, différences nulles écartées (``wilcox``), p par
    énumération **exacte** des 2^n signes sur les rangs moyens : P(|S − T/2| ≥
    |obs − T/2|). ``None`` s'il ne reste aucune différence. Les rangs étant des
    multiples de 1/2, la loi de S se calcule exactement sur des entiers (×2)."""
    non_nulles = [d for d in differences if d != 0]
    if not non_nulles:
        return None
    rangs = rangs_moyens([abs(d) for d in non_nulles])
    poids = [int(2 * r) for r in rangs]
    total = sum(poids)
    obs = sum(w for w, d in zip(poids, non_nulles, strict=True) if d > 0)
    loi: dict[int, int] = {0: 1}
    for w in poids:
        nouvelle = dict(loi)
        for somme, compte in loi.items():
            nouvelle[somme + w] = nouvelle.get(somme + w, 0) + compte
        loi = nouvelle
    seuil = abs(2 * obs - total)
    queue = sum(c for s, c in loi.items() if abs(2 * s - total) >= seuil)
    return queue / 2 ** len(non_nulles)


def friedman_exact(lignes: Sequence[Sequence[Fraction]]) -> float:
    """p de Friedman par énumération des permutations des rangs dans chaque bloc
    (le critère est Σ_j R_j², monotone en Q à ex æquo fixés)."""
    rangs_blocs = [rangs_moyens(list(ligne)) for ligne in lignes]
    k = len(lignes[0])
    obs = sum(sum(r[j] for r in rangs_blocs) ** 2 for j in range(k))
    queue = total = 0
    permutations = [list(set(itertools.permutations(r))) for r in rangs_blocs]
    for choix in itertools.product(*permutations):
        total += 1
        if sum(sum(c[j] for c in choix) ** 2 for j in range(k)) >= obs:
            queue += 1
    return queue / total


def friedman_scipy(colonnes: Sequence[Sequence[float]]) -> float:
    return float(stats.friedmanchisquare(*colonnes).pvalue)


def clopper_pearson(k: int, n: int) -> tuple[float, float]:
    """Intervalle exact de Clopper-Pearson à 95 % (scipy)."""
    ci = stats.binomtest(k, n).proportion_ci(confidence_level=0.95, method="exact")
    return float(ci.low), float(ci.high)
