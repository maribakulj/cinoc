"""Runs répétés et **fourchette** de mesure (couche 6).

Un banc qui n'exécute une configuration qu'une fois ne peut publier qu'une
décimale isolée — et une décimale isolée ne dit pas si l'écart qu'on lui fait
porter dépasse le bruit du dispositif. La règle qui en découle : **≥5 runs par
configuration, publier une fourchette, jamais une décimale isolée.**

Ce module exécute la même spec ``n`` fois et réduit les ``RunResult`` obtenus à
une fourchette par ``(pipeline, vue, métrique)``. Il ne rend aucun verdict : il
donne de quoi voir si une comparaison tient debout.

Ce qui varie d'un run à l'autre n'est pas le code — c'est le **modèle** (un LLM
à température nulle n'est pas déterministe pour autant) et, sur une API, la
version servie derrière un même nom. C'est pourquoi la répétition mesure le
dispositif complet et non un composant.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from statistics import median

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from cinoc.domain.errors import CinocError
from cinoc.domain.evaluation import FailurePolicy, PrincipalQuality, principal_quality
from cinoc.evaluation.result import RunResult

logger = logging.getLogger(__name__)


class MetricSpread(BaseModel):
    """Fourchette d'une métrique sur ``n`` runs de la même configuration."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline: str = Field(min_length=1, max_length=128)
    view: str = Field(min_length=1, max_length=128)
    metric: str = Field(min_length=1, max_length=128)
    #: La politique d'échec des runs de la série et la qualité principale qu'elle
    #: désigne : la fourchette est celle de **cette** quantité (D-313).
    failure_policy: FailurePolicy
    principal_quality: PrincipalQuality
    #: Nombre de runs où la métrique était applicable (``value`` non ``None``).
    n: int = Field(ge=0)
    minimum: float | None = None
    median_value: float | None = None
    maximum: float | None = None
    #: Étendue relative à la médiane, en fraction. ``None`` si la médiane est
    #: nulle ou absente — diviser par zéro dirait « stable » là où on ne sait pas.
    spread: float | None = None

    @property
    def is_single_run(self) -> bool:
        """Un seul run applicable : la « fourchette » n'en est pas une."""
        return self.n <= 1


class VarianceSummary(BaseModel):
    """Bilan de ``n`` exécutions : les fourchettes, et ce qui les a produites."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    runs: int = Field(ge=1)
    corpus: str = Field(min_length=1, max_length=256)
    spreads: tuple[MetricSpread, ...] = ()

    def widest(self, limit: int = 5) -> tuple[MetricSpread, ...]:
        """Les métriques les plus instables — celles qui bornent ce qu'on peut
        affirmer. Une comparaison plus serrée que la plus large d'entre elles
        est du bruit."""
        mesurables = [s for s in self.spreads if s.spread is not None]
        mesurables.sort(key=lambda s: (-(s.spread or 0.0), s.pipeline, s.metric))
        return tuple(mesurables[:limit])


def summarize_runs(results: Sequence[RunResult]) -> VarianceSummary:
    """Réduit des ``RunResult`` de la **même** spec à des fourchettes.

    Refuse une liste vide : il n'y a pas de fourchette de rien. Un seul run est
    accepté et **signalé comme tel** (``is_single_run``) plutôt que présenté
    comme une mesure stable — c'est exactement la confusion que ce module
    existe pour empêcher.
    """
    if not results:
        raise CinocError("summarize_runs : aucun run à résumer.")

    # Une série = (pipeline, vue, métrique, politique d'échec) : deux politiques ne
    # mesurent pas la même quantité, et une fourchette ne les mêle jamais (D-313).
    valeurs: dict[tuple[str, str, str, FailurePolicy], list[float]] = {}
    for result in results:
        policy = result.manifest.failure_policy
        for pipeline in result.pipelines:
            for score in result.principal_aggregate(pipeline):
                if score.value is None:
                    continue
                cle = (pipeline.pipeline, pipeline.view, score.metric, policy)
                valeurs.setdefault(cle, []).append(score.value)

    spreads = []
    for (nom, vue, metrique, politique), serie in sorted(valeurs.items()):
        centre = median(serie)
        etendue = max(serie) - min(serie)
        spreads.append(
            MetricSpread(
                pipeline=nom,
                view=vue,
                metric=metrique,
                failure_policy=politique,
                principal_quality=principal_quality(politique),
                n=len(serie),
                minimum=min(serie),
                median_value=centre,
                maximum=max(serie),
                spread=(etendue / abs(centre)) if centre else None,
            )
        )
    return VarianceSummary(
        runs=len(results),
        corpus=results[0].manifest.corpus_name,
        spreads=tuple(spreads),
    )


#: Ce que porte le nom de la fourchette d'un résultat servi.
VARIANCE_SUFFIX = ".variance"


def variance_path_for(result_path: Path) -> Path:
    """La fourchette d'un ``RunResult`` répété : à côté de lui,
    ``<nom>.variance.json``."""
    return result_path.with_name(f"{result_path.stem}{VARIANCE_SUFFIX}.json")


def read_variance(result_path: Path) -> VarianceSummary | None:
    """La fourchette rangée à côté de ``result_path`` ; ``None`` : un seul passage,
    ou un fichier qui ne se relit pas (dit au journal du serveur)."""
    path = variance_path_for(result_path)
    if not path.is_file():
        return None
    try:
        return VarianceSummary.model_validate_json(path.read_bytes())
    except (OSError, ValidationError) as exc:
        logger.warning("[variance] %s illisible : %s", path.name, exc)
        return None


def run_repeatedly(
    execute: Callable[[int], RunResult], times: int
) -> tuple[tuple[RunResult, ...], VarianceSummary]:
    """Exécute ``times`` fois et renvoie ``(résultats, fourchettes)``.

    ``execute`` reçoit l'index du run (0-based) : l'appelant s'en sert pour
    passer son ``repetition_id`` au run : il entre dans la clé de chaque étape
    du cache. Aucun run n'en relit un autre — répéter sur les mêmes records
    mesurerait le cache, pas le dispositif.
    """
    if times < 1:
        raise CinocError(f"run_repeatedly : {times} runs demandés, minimum 1.")
    results = tuple(execute(i) for i in range(times))
    return results, summarize_runs(results)


__all__ = [
    "VARIANCE_SUFFIX",
    "MetricSpread",
    "VarianceSummary",
    "read_variance",
    "run_repeatedly",
    "summarize_runs",
    "variance_path_for",
]
