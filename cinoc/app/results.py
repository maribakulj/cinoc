"""Entrées/sorties JSON d'un ``RunResult`` (couche 6).

Sérialisation déterministe (Pydantic) pour **sauver** un run et le **comparer**
plus tard (``cinoc compare``). Aucun calcul ici — juste le round-trip.
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from cinoc.domain.errors import CinocError
from cinoc.evaluation.result import RENOTATION, RunResult


class RunResultError(CinocError):
    """Un fichier de résultat est illisible ou n'est pas un ``RunResult`` valide."""


def run_result_bytes(result: RunResult) -> bytes:
    """Les octets d'un ``RunResult`` sur disque : ce que ``dump_run_result`` écrit, et
    ce qu'une archive scelle, octet pour octet (D6)."""
    return result.model_dump_json(indent=2).encode("utf-8")


def dump_run_result(result: RunResult, path: str | Path) -> None:
    """Écrit le ``RunResult`` en JSON (déterministe)."""
    Path(path).write_bytes(run_result_bytes(result))


def write_new_run_result(result: RunResult, path: str | Path) -> None:
    """``dump_run_result`` vers un fichier **neuf** : un résultat déjà là n'est jamais
    remplacé (D-417) — son index et son carnet de revue porteraient sur un autre."""
    try:
        with Path(path).open("xb") as handle:
            handle.write(run_result_bytes(result))
    except FileExistsError as exc:
        raise RunResultError(
            f"{Path(path).name} existe déjà : un résultat n'est pas remplacé."
        ) from exc


@lru_cache(maxsize=256)
def _digest(path: str, _mtime_ns: int, _size: int) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def result_digest(path: Path) -> str:
    """L'empreinte SHA-256 du ``RunResult`` de ``path`` : ce à quoi se lie ce qu'on
    range à côté de lui (index des erreurs, carnet), D-418."""
    try:
        stat = path.stat()
        return _digest(str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    except OSError as exc:
        raise RunResultError(f"RunResult illisible : {exc}.") from exc


def load_run_result(path: str | Path) -> RunResult:
    """Charge un ``RunResult`` depuis un fichier JSON.

    Un JSON **sans** ``schema_version`` est refusé comme un JSON d'un schéma
    antérieur : le lire comme courant ferait passer pour courants des agrégats de
    sens antérieur (N10, rupture explicite).
    """
    try:
        brut = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(brut, dict) and "schema_version" not in brut:
            raise RunResultError(
                "RunResult sans schema_version : sa version est inconnue, le "
                f"fichier n'est ni relu ni converti. {RENOTATION}"
            )
        return RunResult.model_validate(brut)
    except (OSError, ValueError) as exc:  # ValidationError et JSONDecodeError
        raise RunResultError(f"RunResult illisible : {exc}.") from exc


__all__ = [
    "RunResultError",
    "dump_run_result",
    "load_run_result",
    "result_digest",
    "run_result_bytes",
    "write_new_run_result",
]
