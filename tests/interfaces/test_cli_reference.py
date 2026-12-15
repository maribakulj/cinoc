"""``cinoc corpus reference`` : du cache d'un run au corpus noté contre une de ses
chaînes, par la ligne de commande seule (D-438)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from cinoc.interfaces.cli import main

_REFERENCE_VIEW = "référence OCR (pas une vérité-terrain manuelle)"


def _pipeline(label: str) -> dict[str, object]:
    return {
        "name": label,
        "initial_inputs": ["image"],
        "steps": [
            {
                "id": "ocr",
                "kind": "recognition",
                "adapter_name": f"precomputed:{label}",
                "input_types": ["image"],
                "output_types": ["raw_text"],
                "inputs_from": {"image": "__initial__"},
            }
        ],
    }


def _write(path: Path, corpus: dict[str, object], labels: tuple[str, ...]) -> Path:
    spec = {
        "corpus": corpus,
        "pipelines": [_pipeline(label) for label in labels],
        "evaluation": {
            "analyses": "toutes",
            "views": [
                {
                    "name": _REFERENCE_VIEW,
                    "candidate_types": ["raw_text"],
                    "projections_by_source_type": {
                        "reference_text": {
                            "source_type": "reference_text",
                            "target_type": "raw_text",
                            "projector_name": "identity_text",
                        }
                    },
                    "metric_names": ["cer", "wer"],
                }
            ],
        },
        "adapter_kwargs": {
            f"precomputed:{label}": {"source_label": label} for label in labels
        },
    }
    path.write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
    return path


def test_designate_then_measure_the_distance(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    texts = {
        "a": ("le roy dort", "le chat noir"),
        "b": ("le roi dort", "le chat noir"),
        "c": ("le roy dost", "lc chat noir"),
    }
    source = tmp_path / "run"
    source.mkdir()
    for n in (0, 1):
        (source / f"p{n}.png").write_bytes(b"\x89PNG stub")
        for label, lines in texts.items():
            (source / f"p{n}.{label}.txt").write_text(lines[n], encoding="utf-8")
    documents = [{"id": f"p{n}", "image_uri": f"p{n}.png"} for n in (0, 1)]
    first = _write(
        source / "run.yaml", {"name": "c", "documents": documents}, ("a", "b", "c")
    )
    cache = str(tmp_path / "cache")
    out = source / "r.html"
    assert main(["run", str(first), "--resume-dir", cache, "-o", str(out)]) == 0
    asked = ["corpus", "reference", str(first), "--pipeline", "a"]
    assert main([*asked, "--resume-dir", cache]) == 0
    assert "pas une vérité terrain" in capsys.readouterr().out
    corpus = yaml.safe_load((source / "run.reference.yaml").read_text(encoding="utf-8"))
    second = _write(source / "second.yaml", corpus["corpus"], ("b", "c"))
    data = source / "r.json"
    assert main(["run", str(second), "--json", str(data), "-o", str(out)]) == 0
    result = json.loads(data.read_text(encoding="utf-8"))
    kinds = {a["payload"]["kind"] for a in result["analyses"]}
    assert "rank_analyses" not in kinds and "correction" not in kinds
    report = out.read_text(encoding="utf-8")
    assert "Écart à une référence OCR, pas une erreur." in report
    assert "Écart · caractère" in report and "Erreur · caractère" not in report
    assert "plus proche de la référence en premier" in report

    # La chaîne de référence elle-même : refusée avant le run.
    itself = _write(source / "soi.yaml", corpus["corpus"], ("a", "b"))
    assert main(["run", str(itself), "-o", str(out)]) == 1
    assert "zéro d'écart par construction" in capsys.readouterr().err


def test_the_corpus_stays_beside_its_spec(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "run").mkdir()
    spec = str(tmp_path / "run" / "run.yaml")
    asked = ["corpus", "reference", spec, "--pipeline", "a", "--resume-dir", "c"]
    assert main([*asked, "--output", str(tmp_path / "ailleurs.yaml")]) == 1
    assert "dossier de la spec" in capsys.readouterr().err
    (tmp_path / "run" / "run.reference.yaml").write_text("x", encoding="utf-8")
    assert main(asked) == 1
    assert "existe déjà" in capsys.readouterr().err
