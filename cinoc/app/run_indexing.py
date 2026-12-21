"""Indexer les erreurs d'un run à sa fin (couche 6, D-426).

Un run lancé par le web ou par un agent écrit son ``RunResult`` et son cache
(l'archive du job) ; personne n'est là pour lancer ``cinoc errors build``, qui
demande la spec. Ce module le fait à leur place, par **la même fonction**
(:func:`~cinoc.app.error_index.build_error_index`), tant que la spec et le cache
sont là.

Un échec d'indexation est **dit**, jamais avalé, et n'efface pas le run : son
résultat est déjà écrit. Un run qu'aucune vue ne rend indexable ne l'est pas, et
le dit aussi.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from cinoc.adapters.storage.job_store import ErrorIndexState
from cinoc.app.error_index import build_error_index
from cinoc.app.indexed_metrics import indexed_metrics
from cinoc.app.modules import ModuleRegistry
from cinoc.app.structure_index import structure_views
from cinoc.domain.errors import CinocError
from cinoc.domain.run_spec import RunSpec


class IndexOutcome(BaseModel):
    """Ce que l'indexation de fin de run a donné, et pourquoi."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    state: ErrorIndexState
    detail: str


def index_run_errors(
    result_path: Path,
    spec: RunSpec,
    *,
    resume_dir: Path | None,
    registry: ModuleRegistry,
    code_version: str,
    paths_root: Path | None = None,
) -> IndexOutcome:
    """Construit l'index du run de ``result_path`` depuis ``resume_dir`` si la spec
    note une métrique indexable ; rend ce qui s'est passé sans lever pour une
    erreur de Cinoc ou de disque."""
    if resume_dir is None:
        return IndexOutcome(
            state="not_indexable", detail="aucun cache : rien à re-noter."
        )
    if not indexed_metrics(spec) and not structure_views(spec):
        return IndexOutcome(
            state="not_indexable",
            detail="aucune vue ne note une métrique dont l'index range les éditions "
            "ou la structure.",
        )
    try:
        summary = build_error_index(
            result_path,
            spec,
            resume_dir=resume_dir,
            registry=registry,
            code_version=code_version,
            paths_root=paths_root,
        )
    except (CinocError, OSError) as exc:
        return IndexOutcome(state="failed", detail=str(exc))
    return IndexOutcome(
        state="built",
        detail=f"{summary.path} : {summary.units} unités, "
        f"{summary.occurrences} occurrences.",
    )


__all__ = ["IndexOutcome", "index_run_errors"]
