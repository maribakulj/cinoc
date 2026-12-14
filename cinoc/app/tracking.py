"""Un run Cinoc en enregistrements de suivi d'expériences (couche 6, I10, D-433) :
la correspondance **pure**, sans MLflow, que ``cinoc export mlflow`` écrit
(``adapters.storage.mlflow_store``).

**Exporter, c'est copier, jamais résumer** (H3) :

- un run parent par run Cinoc (paramètres du manifeste, inférence appariée en
  artefact JSON), un enfant par pipeline (sa composition, les versions de ses
  briques, ses agrégats) ;
- chaque agrégat principal — celui que désigne la politique d'échec du run — part
  sous ``vue/métrique`` avec ses effectifs, en métriques sœurs
  ``vue/métrique.support`` (n notés) et ``.expected`` (n attendus), et son macro
  quand le run en publie un (``.macro``) ;
- une valeur absente ne part **jamais** comme 0 : en étiquette
  ``absent/vue/métrique``, avec son motif et ses effectifs ;
- l'expérience est nommée par la **série** — corpus, politique d'échec et qualité
  principale, profil de chaque vue : deux runs ne partagent une expérience que
  s'ils se comparent (``cinoc history`` ne les met pas non plus dans la même
  série) ;
- un nom que le suivi réécrirait (caractère hors de ``[/\\w.\\- ]``, chemin non
  canonique, plus de 250 caractères) est **refusé en le nommant**, jamais
  arrangé : deux noms arrangés pourraient se confondre.

Rien n'est recalculé : les nombres sont ceux du ``RunResult``, l'inférence celle
qu'il publie (``app.run_inference``).
"""

from __future__ import annotations

import posixpath
import re
from pathlib import Path

from cinoc.adapters.storage.mlflow_store import (
    RUN_TAG,
    Published,
    TrackingRun,
    mlflow_client,
    publish,
)
from cinoc.app.results import load_run_result
from cinoc.app.run_inference import InferenceQuery, run_inference
from cinoc.domain.errors import CinocError
from cinoc.domain.evaluation import principal_quality
from cinoc.evaluation.result import MetricScore, PipelineResult, RunResult

#: Les noms de clés que tout suivi MLflow accepte tels quels (Windows compris).
_KEY = re.compile(r"[/\w.\- ]{1,250}")
#: Préfixe de l'étiquette d'une valeur absente.
ABSENT = "absent"


class TrackingError(CinocError):
    """Un run que le suivi ne recevrait pas tel quel (nom qu'il réécrirait)."""


def tracking_runs(result: RunResult) -> tuple[TrackingRun, ...]:
    """Le run parent de ``result``, puis un enfant par pipeline (ordre des noms)."""
    manifest = result.manifest
    experiment = _experiment(result)
    parent = TrackingRun(
        experiment=experiment,
        run_name=manifest.run_id,
        parent=None,
        params=_parent_params(result),
        metrics={},
        tags={"cinoc.kind": "run", RUN_TAG: manifest.run_id},
        artifacts={
            "inference.json": run_inference(result, InferenceQuery()).model_dump_json(
                indent=1
            )
        },
    )
    by_pipeline: dict[str, list[PipelineResult]] = {}
    for entry in result.pipelines:
        by_pipeline.setdefault(entry.pipeline, []).append(entry)
    children = tuple(
        _child(result, experiment, name, entries)
        for name, entries in sorted(by_pipeline.items())
    )
    return (parent, *children)


def export_to_mlflow(
    result_path: Path, *, tracking_uri: str | None, report: Path | None = None
) -> tuple[Published, tuple[TrackingRun, ...]]:
    """Exporte le run de ``result_path`` vers le suivi ``tracking_uri`` (``None`` :
    celui de l'environnement), avec son rapport HTML s'il est donné ; rend ce qui
    a été écrit. La capacité de ``cinoc export mlflow``."""
    if report is not None and not report.is_file():
        raise TrackingError(f"rapport introuvable : {report}.")
    runs = tracking_runs(load_run_result(result_path))
    return publish(runs, mlflow_client(tracking_uri), report=report), runs


def _experiment(result: RunResult) -> str:
    manifest = result.manifest
    profiles = ", ".join(
        f"{view.name}={view.normalization_profile or 'brut'}"
        for view in sorted(manifest.view_specs, key=lambda v: v.name)
    )
    return (
        f"cinoc · {manifest.corpus_name} · {manifest.failure_policy}/"
        f"{principal_quality(manifest.failure_policy)} · {profiles}"
    )


def _parent_params(result: RunResult) -> dict[str, str]:
    manifest = result.manifest
    params = {
        RUN_TAG: manifest.run_id,
        "code_version": manifest.code_version,
        "corpus_name": manifest.corpus_name,
        "corpus_identity": (
            str(manifest.corpus_identity)
            if manifest.corpus_identity is not None
            else "non calculée"
        ),
        "n_documents": str(manifest.n_documents),
        "failure_policy": manifest.failure_policy,
        "principal_quality": principal_quality(manifest.failure_policy),
    }
    if manifest.unicode_version is not None:
        params["unicode_version"] = manifest.unicode_version
    if manifest.derived_from is not None:  # l'archive dont le run est réévalué
        params["derived_from"] = manifest.derived_from
    for view in manifest.view_specs:
        params[_key("profile", view.name)] = view.normalization_profile or "brut"
    return params


def _child(
    result: RunResult, experiment: str, name: str, entries: list[PipelineResult]
) -> TrackingRun:
    manifest = result.manifest
    spec = next((p for p in manifest.pipeline_specs if p.name == name), None)
    steps = () if spec is None else spec.steps
    params = {
        "pipeline": name,
        "steps": " → ".join(f"{s.id}={s.adapter_name}" for s in steps) or "—",
    }
    for step in steps:
        version = manifest.module_versions.get(step.adapter_name, "inconnue")
        params[_key("module", step.id)] = f"{step.adapter_name}={version}"
    metrics: dict[str, float] = {
        "failed_units": float(
            sum(1 for u in result.usage if u.pipeline == name and u.outcome != "ok")
        )
    }
    tags = {"cinoc.kind": "pipeline", RUN_TAG: manifest.run_id, "cinoc.pipeline": name}
    for entry in entries:
        for score in result.principal_aggregate(entry):
            key = _key(entry.view, score.metric)
            if score.value is None:
                tags[_key(ABSENT, key)] = _absence(score)
                continue
            metrics[key] = score.value
            if score.support is not None:
                metrics[f"{key}.support"] = float(score.support)
            if score.expected is not None:
                metrics[f"{key}.expected"] = float(score.expected)
            if score.macro is not None:
                metrics[f"{key}.macro"] = score.macro
    return TrackingRun(
        experiment=experiment,
        run_name=f"{manifest.run_id} · {name}",
        parent=manifest.run_id,
        params=params,
        metrics=metrics,
        tags=tags,
        artifacts={},
    )


def _absence(score: MetricScore) -> str:
    """Pourquoi un agrégat n'a pas de valeur, et ses effectifs."""
    counts = f"({score.support or 0} sur {score.expected or 0} attendus)"
    if score.scalar_reason is not None:
        return f"indéfini : {score.scalar_reason} {counts}"
    why = ", ".join(f"{k}={v}" for k, v in sorted((score.coverage or {}).items()))
    return f"non noté : {why} {counts}" if why else f"non noté {counts}"


def _key(*parts: str) -> str:
    """``parts`` joints par ``/``, refusés si le suivi les réécrirait."""
    for part in parts:
        if not _KEY.fullmatch(part) or posixpath.normpath(part) != part:
            raise TrackingError(
                f"nom {part!r} : un suivi MLflow ne l'accepte pas tel quel "
                "(lettres, chiffres, _ - . espace et /) ; renommez-le dans la spec."
            )
    key = "/".join(parts)
    if len(key) > 250:
        raise TrackingError(f"clé {key!r} : plus de 250 caractères.")
    return key


__all__ = ["ABSENT", "TrackingError", "export_to_mlflow", "tracking_runs"]
