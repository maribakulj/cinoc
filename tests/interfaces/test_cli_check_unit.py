"""``cinoc run --check`` dit l'unité que les tests supposent (D-315).

Cinoc ne crée jamais de grappe : il ne sait pas ce qui lie deux pages. Sans
déclaration, il le dit avant le run — 100 pages de deux journaux ne sont pas
100 preuves indépendantes — et se tait quand des grappes sont déclarées.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from cinoc.interfaces.cli import main

_EXEMPLE = Path(__file__).resolve().parents[2] / "examples"


def _exemple(tmp_path: Path, *, grappes: bool) -> Path:
    shutil.copytree(_EXEMPLE, tmp_path / "examples")
    config = tmp_path / "examples" / "config.yaml"
    if grappes:
        brut = yaml.safe_load(config.read_text(encoding="utf-8"))
        for document in brut["corpus"]["documents"]:
            document["cluster"] = "source-unique"
        config.write_text(yaml.safe_dump(brut, allow_unicode=True), encoding="utf-8")
    return config


def test_check_says_documents_are_assumed_independent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["run", str(_exemple(tmp_path, grappes=False)), "--check"]) == 0
    sortie = capsys.readouterr().out
    assert "supposé indépendant des autres" in sortie
    assert "Spec valide" in sortie


def test_check_is_silent_when_clusters_are_declared(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["run", str(_exemple(tmp_path, grappes=True)), "--check"]) == 0
    assert "supposé indépendant" not in capsys.readouterr().out
