"""Le journal des actions (couche 6, G6) : qui a fait quoi, avec quel résultat.

Un run lancé, refusé, annulé, re-noté, son index des erreurs, et sa fin : chaque
action prise par la station — une personne sur le web, un agent par MCP — laisse
une ligne. Le
fichier est en **ajout seul** (JSON Lines, une ligne par action) : aucune
fonction ne le réécrit ni ne l'efface, et une ligne écrite est synchronisée sur
le disque avant que l'action ne soit rendue. Une action sans ligne est un défaut
(``tests/interfaces/test_mcp_actions.py``).

Hors du journal : ``cinoc run`` lancé à la main (la personne est à son
terminal, les fichiers qu'il écrit sont sa trace) et les notes du carnet, qui
sont déjà en ajout seul, avec leur auteur (``app.notebook``).
"""

from __future__ import annotations

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

#: Le nom du journal, dans le dossier des rapports qu'il concerne.
JOURNAL_NAME = "journal.jsonl"

Actor = Literal["person", "agent"]
Action = Literal["run_launch", "run_end", "run_cancel", "run_rescore", "error_index"]
Outcome = Literal["accepted", "refused", "done", "failed", "cancelled"]
Transport = Literal["web", "mcp"]


class ActionRecord(BaseModel):
    """Une ligne du journal."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    at: str
    actor: Actor
    transport: Transport
    action: Action
    #: Ce sur quoi porte l'action : la spec, le job, le run.
    target: str
    outcome: Outcome
    detail: str = ""


class ActionJournal:
    """Le journal d'un dossier de rapports, sûr entre fils d'exécution."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        return self._path

    def record(
        self,
        *,
        actor: Actor,
        transport: Literal["web", "mcp"],
        action: Action,
        target: str,
        outcome: Outcome,
        detail: str = "",
    ) -> ActionRecord:
        """Ajoute une ligne, synchronisée sur le disque, et la rend."""
        entry = ActionRecord(
            at=datetime.now(UTC).isoformat(timespec="seconds"),
            actor=actor,
            transport=transport,
            action=action,
            target=target,
            outcome=outcome,
            detail=detail,
        )
        line = json.dumps(entry.model_dump(), ensure_ascii=False) + "\n"
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())
        return entry


def read_journal(path: Path) -> tuple[ActionRecord, ...]:
    """Les lignes du journal, dans l'ordre ; aucune si le fichier n'existe pas."""
    if not path.is_file():
        return ()
    with path.open(encoding="utf-8") as handle:
        return tuple(
            ActionRecord.model_validate_json(line) for line in handle if line.strip()
        )


__all__ = [
    "JOURNAL_NAME",
    "Action",
    "ActionJournal",
    "ActionRecord",
    "Actor",
    "Outcome",
    "Transport",
    "read_journal",
]
