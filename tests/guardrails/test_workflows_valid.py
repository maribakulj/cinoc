"""Chaque workflow GitHub est un YAML valide qui déclare des jobs.

Un workflow invalide (un ``:`` non cité dans un nom d'étape) ne lance **aucun** job
— et la CI ne rougit pas : rien ne s'exécute. Ce garde-fou le fait voir en local.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

WORKFLOWS = sorted(
    (Path(__file__).resolve().parents[2] / ".github" / "workflows").glob("*.yml")
)


def test_there_are_workflows() -> None:
    assert WORKFLOWS, "aucun workflow sous .github/workflows"


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_a_workflow_parses_and_declares_jobs(path: Path) -> None:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(document, dict), f"{path.name} : le YAML n'est pas un mapping"
    jobs = document.get("jobs")
    assert isinstance(jobs, dict) and jobs, f"{path.name} : aucun job déclaré"
    for name, job in jobs.items():
        assert isinstance(job, dict), f"{path.name} : job {name!r} : pas un mapping"
        assert "steps" in job or "uses" in job, (
            f"{path.name} : le job {name!r} n'a ni étapes ni workflow appelé"
        )
