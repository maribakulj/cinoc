"""Outillage de la tranche I (inférence conditionnelle, ``CONTRATS.md`` § 2.1 d).

Un seul endroit où l'on renomme quand l'implémentation choisit un autre nom que
celui que le contrat laisse libre. Rien ici ne calcule ce que les tests
vérifient avec Cinoc : les **oracles** (énumération exhaustive des échanges de
signe, énumération des permutations de rangs sur ``Fraction``, Holm écrit à la
main, bornes de Clopper-Pearson de scipy) n'appellent pas ``cinoc.evaluation``.

**Ce que le contrat fixe** (§ 2.1 d, § 3 A3 A5 A8 A9 A10, § 6.1 B2 B4 B5 B9) :

- SF = changement de signe exact sur r_d(δ) = e_d − δ·n_d (Δ micro) ou
  d_d(δ) = r_A,d − r_B,d − δ (Δ macro) ; p = p(0) ; IC = {δ : p(δ) > α} ;
  énumération si 2^n ≤ 2^16, sinon tirages, B + 1 ≥ m/α, graine déclarée ;
- permutation des rangs : Wilcoxon par paire (``zero_method="wilcox"``,
  ``PermutationMethod`` explicite), Friedman si k ≥ 3 ; « non calculé » à
  variance nulle ;
- Holm sur la famille **déclarée** (vue, métrique, estimande, paire), m publié
  avec ⌈1 + log₂(m/α)⌉ ; sans déclaration, aucune inférence confirmatoire ;
- les familles à dénominateur d'hypothèse (F1, MER, exactitudes au micro,
  précisions, τ) : « inférence non estimable », Δ ponctuel publié ;
- grappes déclarées : l'unité de SF est la grappe, triée par son plus petit id
  de document.

**Ce qu'il ne fixe pas**, centralisé ici (forme attendue, **renommable en un seul
endroit sans toucher aux attendus** ; chaque entrée est une question remontée
dans le rapport de la session) :

- où et comment le ``RunResult`` publie un résultat de SF par
  (vue, métrique, estimande, paire) : ``enregistrement`` parcourt tous les
  payloads d'analyse et retient le nœud qui porte la paire, l'estimande et une
  p ; les noms de champs lus sont les tuples ``CLES_*`` ci-dessous (le premier
  présent l'emporte) ;
- la forme de la déclaration des hypothèses dans la spec (``declarer`` essaie
  les formes de ``FORMES_DECLARATION`` contre ``EvaluationSpec`` et lève
  ``ContratNonImplemente`` si aucune n'est acceptée) ;
- la façon dont une analyse de rangs se nomme comme telle (``nom_de_rangs``) ;
- le mot qui dit « confirmatoire » / « non estimable » / « exploratoire » ;
- la représentation d'un IC non borné (``None``, ``inf`` ou un drapeau).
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
_ABSENT = object()

# --------------------------------------------------------------------------
# Noms que le contrat laisse libres (une question par tuple, voir le rapport)
# --------------------------------------------------------------------------

CLES_P = ("p_value", "p", "p_raw", "p_brute", "p_sf")
CLES_P_CORRIGEE = ("p_holm", "p_adjusted", "p_corrected", "p_corrigee", "p_adj")
CLES_STATUT = ("status", "statut")
CLES_MOTIF = ("reason", "motif", "not_estimable_reason", "not_computed")
CLES_IC_OBJET = ("ci", "ic", "interval", "confidence_interval")
CLES_IC_BORNES = (
    ("lower", "upper"),
    ("ci_lower", "ci_upper"),
    ("ic_lower", "ic_upper"),
    ("low", "high"),
)
CLES_IC_NON_BORNE = ("ci_unbounded", "ic_non_borne", "unbounded")
CLES_UNITES = ("n_units", "n_unites", "n_documents", "n")
CLES_M = ("family_size", "m", "m_family")
CLES_N0 = ("n0_required", "n0_requis", "required_units", "n_required", "n0")
CLES_N_EFF_REF = ("n_eff_ref", "n_eff_reference", "kish_ref")
CLES_REJET_POSSIBLE = ("rejection_possible", "rejet_possible", "can_reject")
CLES_REJET_IMPOSSIBLE = ("no_rejection_possible", "rejet_impossible", "cannot_reject")
CLES_ESTIMANDE = ("estimand", "estimande")
CLES_PIPELINES = ("pipelines", "names")

MOT_CONFIRMATOIRE = re.compile(r"(?i)confirm")
MOT_EXPLORATOIRE = re.compile(r"(?i)explor")
MOT_NON_ESTIMABLE = re.compile(r"(?i)non[_ -]?estim|not[_ -]?estim|inestim")
MOT_AUCUN_REJET = re.compile(
    r"(?i)no[_ -]?rejection|aucun[_ ]rejet|rejet[_ ]impossible|cannot[_ ]reject"
)
MOT_RANGS = re.compile(r"(?i)rank|rang")
MOT_BOOTSTRAP = re.compile(
    r"(?i)bootstrap|percentile|studentis|studentiz|\bba\b|\bps\b"
)

#: Formes de déclaration essayées, dans l'ordre, contre ``EvaluationSpec``.
FORMES_DECLARATION = ("hypotheses_avec_role", "deux_listes")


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
        analyses: object = "toutes",
        failure_policy: str = "exclude",
    ) -> RunResult:
        """``Bench.run`` (mêmes unités, même manifeste) avec, en plus, les
        hypothèses déclarées dans la spec et le corpus à grappes."""
        usage = [
            unit_usage(
                d, p, steps=("step",), outcome="failed", reason="engine",
                message="panne simulée",
            )
            for p, d in self.failed
        ]
        for p, by_doc in self.outputs.items():
            usage += [
                unit_usage(d, p, ResourceUsage(duration_seconds=1.0),
                           steps=("step",), outcome="ok")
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
        declaration = declarer(hypotheses) if hypotheses else {}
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


def monter_ner(
    racine: Path, docs: Sequence[DocNer], pipelines: Sequence[str]
) -> Banc:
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
# Déclarer une famille (forme non fixée par le contrat)
# --------------------------------------------------------------------------


def _entree(h: Hyp, *, avec_role: bool) -> dict[str, str]:
    entree = {
        "view": h.view,
        "metric": h.metric,
        "estimand": h.estimand,
        "a": h.a,
        "b": h.b,
    }
    if avec_role:
        entree["role"] = h.role
    return entree


def declarer(hypotheses: Sequence[Hyp]) -> dict[str, Any]:
    """Les champs d'``EvaluationSpec`` qui déclarent ``hypotheses`` (B4), selon
    la première forme de ``FORMES_DECLARATION`` que la spec accepte."""
    candidats: dict[str, dict[str, Any]] = {
        "hypotheses_avec_role": {
            "hypotheses": tuple(_entree(h, avec_role=True) for h in hypotheses)
        },
        "deux_listes": {
            "principal_hypotheses": tuple(
                _entree(h, avec_role=False) for h in hypotheses
                if h.role == "principal"
            ),
            "secondary_hypotheses": tuple(
                _entree(h, avec_role=False) for h in hypotheses
                if h.role != "principal"
            ),
        },
    }
    for forme in FORMES_DECLARATION:
        try:
            EvaluationSpec(**candidats[forme])
        except ValidationError:
            continue
        return candidats[forme]
    raise ContratNonImplemente(
        "EvaluationSpec ne déclare aucune famille d'hypothèses (CONTRATS.md "
        "§ 2.1 d, B4 : « la spec déclare, avant l'expérience, ses hypothèses "
        "principales et secondaires ») ; champs : "
        f"{sorted(EvaluationSpec.model_fields)}"
    )


# --------------------------------------------------------------------------
# Lire ce que le RunResult publie (forme attendue)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Enr:
    """Un nœud du ``RunResult`` qui porte un résultat d'inférence."""

    genre: str
    chemin: tuple[str, ...]
    noeud: Mapping[str, Any]

    def lire(self, cles: Sequence[str], defaut: Any = _ABSENT) -> Any:
        for cle in cles:
            if cle in self.noeud:
                return self.noeud[cle]
        return defaut

    def exiger(self, cles: Sequence[str], ou: str) -> Any:
        valeur = self.lire(cles)
        if valeur is _ABSENT:
            raise ContratNonImplemente(
                f"résultat d'inférence sans champ parmi {tuple(cles)} "
                f"(CONTRATS.md {ou}) ; champs : {sorted(self.noeud)}"
            )
        return valeur

    # --- lectures -----------------------------------------------------
    def p(self) -> float | None:
        valeur = self.lire(CLES_P, None)
        return None if valeur is None else float(valeur)

    def p_corrigee(self) -> float | None:
        valeur = self.lire(CLES_P_CORRIGEE, None)
        return None if valeur is None else float(valeur)

    def statut(self) -> str:
        return str(self.lire(CLES_STATUT, ""))

    def motif(self) -> str:
        return str(self.lire(CLES_MOTIF, "") or "")

    def unites(self) -> int:
        return int(self.exiger(CLES_UNITES, "§ 2.1 d, n unités"))

    def ic(self) -> tuple[float, float] | None:
        """``(bas, haut)`` ; ``None`` si aucun IC n'est publié ; ``±inf`` pour
        une borne absente ou infinie (IC non borné)."""
        objet = self.lire(CLES_IC_OBJET, None)
        bas = haut = _ABSENT
        if isinstance(objet, Mapping):
            for b, h in CLES_IC_BORNES:
                if b in objet:
                    bas, haut = objet[b], objet[h]
                    break
        elif isinstance(objet, Sequence) and not isinstance(objet, str):
            bas, haut = objet[0], objet[1]
        else:
            for b, h in CLES_IC_BORNES:
                if b in self.noeud:
                    bas, haut = self.noeud[b], self.noeud[h]
                    break
        if bas is _ABSENT:
            return None
        return (
            -math.inf if bas is None else float(bas),
            math.inf if haut is None else float(haut),
        )

    def ic_non_borne(self) -> bool:
        drapeau = self.lire(CLES_IC_NON_BORNE, None)
        if isinstance(drapeau, bool):
            return drapeau
        ic = self.ic()
        return ic is not None and not all(math.isfinite(x) for x in ic)

    def confirmatoire(self) -> bool:
        return bool(MOT_CONFIRMATOIRE.search(self.statut()))

    def exploratoire(self) -> bool:
        return bool(MOT_EXPLORATOIRE.search(self.statut()))

    def non_estimable(self) -> bool:
        if self.lire(("estimable",), None) is False:
            return True
        return bool(MOT_NON_ESTIMABLE.search(self.statut() + " " + self.motif()))

    def aucun_rejet_possible(self) -> bool:
        if self.lire(CLES_REJET_POSSIBLE, None) is False:
            return True
        if self.lire(CLES_REJET_IMPOSSIBLE, None) is True:
            return True
        return bool(MOT_AUCUN_REJET.search(self.statut() + " " + self.motif()))

    def n_eff_ref(self) -> float:
        return float(self.exiger(CLES_N_EFF_REF, "§ 2.1 d, diagnostic de levier B9a"))

    def nom_de_rangs(self) -> bool:
        """Cette analyse se nomme « de rangs » (B5)."""
        etiquettes = [self.genre, *self.chemin]
        etiquettes += [
            str(self.noeud[c]) for c in ("kind", "family", "name", "label")
            if c in self.noeud
        ]
        return any(MOT_RANGS.search(e) for e in etiquettes)

    def test(self) -> str | None:
        valeur = self.noeud.get("test")
        return None if valeur is None else str(valeur)


def _noeuds(
    noeud: Any, contexte: Mapping[str, Any], chemin: tuple[str, ...]
) -> Iterator[tuple[Mapping[str, Any], Mapping[str, Any], tuple[str, ...]]]:
    """Tous les dictionnaires de ``noeud`` avec le contexte hérité des parents
    (paire ``a``/``b``, estimande) et le chemin des clés."""
    if isinstance(noeud, Mapping):
        ici = dict(contexte)
        if "a" in noeud and "b" in noeud:
            ici["paire"] = frozenset((noeud["a"], noeud["b"]))
        for cle in CLES_ESTIMANDE:
            if cle in noeud:
                ici["estimande"] = noeud[cle]
        yield noeud, ici, chemin
        for cle, valeur in noeud.items():
            yield from _noeuds(valeur, ici, (*chemin, str(cle)))
    elif isinstance(noeud, (list, tuple)):
        for valeur in noeud:
            yield from _noeuds(valeur, contexte, chemin)


def _pipelines_du_noeud(noeud: Mapping[str, Any], contexte: Mapping[str, Any]) -> Any:
    if "paire" in contexte:
        return contexte["paire"]
    for cle in CLES_PIPELINES:
        noms = noeud.get(cle)
        if isinstance(noms, (list, tuple)) and all(isinstance(n, str) for n in noms):
            return frozenset(noms)
    rangs = noeud.get("mean_ranks")
    if rangs:
        return frozenset(r["pipeline"] for r in rangs)
    return None


def _porte_un_resultat(noeud: Mapping[str, Any]) -> bool:
    return any(
        cle in noeud
        for cle in (*CLES_P, *CLES_P_CORRIGEE, *CLES_STATUT, *CLES_MOTIF)
    )


Source = RunResult | Mapping[str, Any]


def charges(source: Source) -> list[tuple[str, dict[str, Any]]]:
    """``(vue, payload)`` de chaque analyse d'un ``RunResult`` ou de son JSON
    relu (une campagne commitée)."""
    if isinstance(source, Mapping):
        return [(a["view"], dict(a["payload"])) for a in source["analyses"]]
    return [
        (a.view, a.payload.model_dump(mode="python")) for a in source.analyses
    ]


def enregistrements(
    resultat: Source, vue: str, metrique: str
) -> list[Enr]:
    """Tous les nœuds d'inférence (p, statut ou motif) de (vue, métrique), toutes
    analyses confondues."""
    trouves: list[Enr] = []
    for vue_analyse, brut in charges(resultat):
        if vue_analyse != vue:
            continue
        if brut.get("metric") not in (metrique, None):
            continue
        genre = str(brut.get("kind", ""))
        for noeud, contexte, chemin in _noeuds(brut, {}, ()):
            if not _porte_un_resultat(noeud):
                continue
            if brut.get("metric") is None and noeud.get("metric") != metrique:
                continue
            trouves.append(Enr(genre, chemin, {**noeud, "_contexte": contexte}))
    return trouves


def _contexte(e: Enr) -> Mapping[str, Any]:
    return e.noeud.get("_contexte", {})  # type: ignore[no-any-return]


def _estimande_de(e: Enr) -> str | None:
    valeur = _contexte(e).get("estimande")
    if valeur is not None:
        return str(valeur)
    for etiquette in e.chemin:
        if etiquette in ("micro", "macro"):
            return etiquette
    return None


def enregistrement(
    resultat: Source, vue: str, metrique: str, estimande: str, a: str, b: str
) -> Enr:
    """Le résultat de SF de (vue, métrique, estimande, paire) (§ 2.1 d)."""
    candidats = [
        e
        for e in enregistrements(resultat, vue, metrique)
        if e.test() not in ("wilcoxon", "friedman")
        and not e.nom_de_rangs()
        and _estimande_de(e) == estimande
        and _pipelines_du_noeud(e.noeud, _contexte(e)) == frozenset((a, b))
    ]
    if not candidats:
        raise ContratNonImplemente(
            f"aucun résultat d'inférence ({vue!r}, {metrique!r}, {estimande!r}, "
            f"paire {a!r}/{b!r}) dans le RunResult (CONTRATS.md § 2.1 d : SF par "
            "paire et estimande) ; payloads d'analyse : "
            f"{sorted({str(b.get('kind')) for _, b in charges(resultat)})}"
        )
    return candidats[0]


def analyse_de_rangs(
    resultat: Source, vue: str, metrique: str, pipelines: Sequence[str]
) -> Enr:
    """L'analyse de rangs de ``pipelines`` pour (vue, métrique) : un Wilcoxon
    pour une paire, un Friedman pour k ≥ 3 (§ 2.1 d, B5). Calculée ou non : un
    résultat « non calculé » n'a pas de nom de test mais garde sa place."""
    voulu = frozenset(pipelines)
    attendu = "wilcoxon" if len(voulu) == 2 else "friedman"
    candidats = [
        e
        for e in enregistrements(resultat, vue, metrique)
        if _estimande_de(e) not in ("micro", "macro")
        and e.test() in (attendu, None)
        and _pipelines_du_noeud(e.noeud, _contexte(e)) == voulu
    ]
    if not candidats:
        raise ContratNonImplemente(
            f"aucune analyse de rangs ({attendu}) pour {sorted(voulu)} "
            f"({vue!r}, {metrique!r}) dans le RunResult (CONTRATS.md § 2.1 d, "
            "A5 : Wilcoxon par paire, Friedman si k ≥ 3)"
        )
    return candidats[0]


def rangs_calcules(resultat: Source, vue: str, metrique: str) -> set[str]:
    """Les noms de test de rangs effectivement calculés pour (vue, métrique)."""
    return {
        e.test()  # type: ignore[misc]
        for e in enregistrements(resultat, vue, metrique)
        if e.test() in ("wilcoxon", "friedman")
    }


def tous_les_resultats(resultat: Source) -> list[tuple[str, Enr]]:
    """Chaque nœud d'inférence de toutes les vues/métriques : ``(vue, Enr)``."""
    sortie: list[tuple[str, Enr]] = []
    for vue_analyse, brut in charges(resultat):
        for noeud, contexte, chemin in _noeuds(brut, {}, ()):
            if _porte_un_resultat(noeud):
                ligne = Enr(str(brut.get("kind", "")), chemin,
                            {**noeud, "_contexte": contexte})
                sortie.append((vue_analyse, ligne))
    return sortie


def intervalles_marginaux(resultat: Source) -> list[Mapping[str, Any]]:
    """Les intervalles **par pipeline** publiés (``pipeline``, ``lower``,
    ``upper``) : aucune procédure d'IC marginal n'est validée en 1.0 (§ 6.3 R4)."""
    trouves: list[Mapping[str, Any]] = []
    for _vue, brut in charges(resultat):
        trouves += [
            noeud
            for noeud, _contexte_, _chemin in _noeuds(brut, {}, ())
            if {"pipeline", "lower", "upper"} <= set(noeud)
        ]
    return trouves


def famille_publiee(resultat: Source) -> tuple[int, int]:
    """``(m, n₀ requis)`` de la famille déclarée, tels que publiés (B4)."""
    for _vue, brut in charges(resultat):
        for noeud, _, _ in _noeuds(brut, {}, ()):
            m = next((noeud[c] for c in CLES_M if c in noeud), _ABSENT)
            n0 = next((noeud[c] for c in CLES_N0 if c in noeud), _ABSENT)
            if m is not _ABSENT and n0 is not _ABSENT and n0 is not None:
                return int(m), int(n0)
    raise ContratNonImplemente(
        "aucune famille publiée avec sa taille m et son n₀ requis "
        "(CONTRATS.md § 2.1 d : « chaque famille déclarée est publiée avec son "
        "m et le n₀ requis, ⌈1 + log₂(m/α)⌉ »)"
    )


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
    acceptees = [
        (bas, haut) for bas, haut, x in regions if p_sf(ev - x * nv) > alpha
    ]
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
