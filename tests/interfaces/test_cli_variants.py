"""I8 (D-431) : ``cinoc run spec.yaml --variant clé=valeur`` lit la même liste de
variantes que l'agent, par la même fonction (``app.variants.vary_spec``)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from cinoc.interfaces.cli import main

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
SOURCE = "tesseract.ocr.source_label"


@pytest.fixture
def config(tmp_path: Path) -> Path:
    shutil.copytree(EXAMPLES, tmp_path / "ex")
    return tmp_path / "ex" / "config.yaml"


def _declare(config: Path) -> None:
    (config.parent / "config.variants.yaml").write_text(
        yaml.safe_dump({SOURCE: ["tesseract"]}), encoding="utf-8"
    )


def test_a_declared_variant_runs_under_its_own_name(
    config: Path, tmp_path: Path
) -> None:
    _declare(config)
    out = tmp_path / "r.json"
    code = main(
        ["run", str(config), "--variant", f"{SOURCE}=tesseract",
         "-o", str(tmp_path / "r.html"), "--json", str(out)]
    )  # fmt: skip
    assert code == 0
    run_id = json.loads(out.read_text(encoding="utf-8"))["manifest"]["run_id"]
    assert run_id.startswith("exemple-v")


def test_check_lists_what_may_vary(
    config: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _declare(config)
    assert main(["run", str(config), "--check"]) == 0
    printed = capsys.readouterr().out
    assert f"Variante   : {SOURCE} — 'tesseract'" in printed


@pytest.mark.parametrize(
    ("declare", "variant", "message"),
    [
        (True, f"{SOURCE}=kraken", "hors des valeurs déclarées"),
        (True, "pero.ocr.source_label=pero", "hors de la liste des variantes"),
        (False, f"{SOURCE}=tesseract", "aucune liste de variantes"),
    ],
)
def test_a_variant_outside_the_list_is_refused(
    config: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    declare: bool,
    variant: str,
    message: str,
) -> None:
    if declare:
        _declare(config)
    code = main(["run", str(config), "--variant", variant,
                 "-o", str(tmp_path / "r.html")])  # fmt: skip
    assert code != 0
    assert message in capsys.readouterr().err
    assert not (tmp_path / "r.html").exists()


def test_a_variant_needs_a_written_spec(
    config: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["run", str(config), "--recipe", "ocr", "--variant", "a.b.c=1"])
    assert code != 0
    assert "--variant" in capsys.readouterr().err
