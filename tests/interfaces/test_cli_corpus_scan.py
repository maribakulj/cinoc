"""``cinoc corpus scan DOSSIER`` : le YAML d'un dossier local, puis un run sans spec."""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.app.loader import load_corpus_spec
from cinoc.app.results import load_run_result
from cinoc.interfaces.cli import main

_PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16


def test_scan_then_score_existing_outputs_without_a_spec(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for nom, gt, lu in (("p1", "le soleil", "le so1eil"), ("p2", "la lune", "la lune")):
        (tmp_path / f"{nom}.png").write_bytes(_PNG)
        (tmp_path / f"{nom}.gt.txt").write_text(gt, encoding="utf-8")
        (tmp_path / f"{nom}.ocr.txt").write_text(lu, encoding="utf-8")
    assert main(["corpus", "scan", str(tmp_path)]) == 0
    sortie = capsys.readouterr().out
    assert "2 document(s)" in sortie
    assert "Aucune grappe" in sortie  # le piège des documents liés est dit
    yaml_corpus = tmp_path / "corpus.yaml"
    corpus = load_corpus_spec(yaml_corpus)
    assert [d.id for d in corpus.documents] == ["p1", "p2"]
    premiere_image = yaml_corpus.read_text(encoding="utf-8").split("image_uri: ")[1]
    assert premiere_image.split()[0] == "p1.png"  # relatif : le dossier se déplace
    json_run = tmp_path / "r.json"
    code = main([
        "run", str(yaml_corpus), "--recipe", "ocr_simple", "--brick", "ocr=precomputed",
        "-o", str(tmp_path / "r.html"), "--json", str(json_run),
    ])
    assert code == 0
    cer = next(
        m.value
        for p in load_run_result(json_run).pipelines
        if p.view == "texte"
        for m in p.conditional_aggregate
        if m.metric == "cer"
    )
    assert cer == pytest.approx(1 / 16)  # « so1eil » : une substitution sur 16


def test_scan_writes_where_it_is_told(tmp_path: Path) -> None:
    """Dans un dossier parent : le YAML se relit, chemins sous lui."""
    dossier = tmp_path / "pages"
    dossier.mkdir()
    (dossier / "p1.png").write_bytes(_PNG)
    cible = tmp_path / "c.yaml"
    assert main(["corpus", "scan", str(dossier), "-o", str(cible), "--name", "n"]) == 0
    corpus = load_corpus_spec(cible)
    assert corpus.name == "n"
    assert not (dossier / "corpus.yaml").exists()


def test_scan_refuses_a_yaml_no_run_could_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dossier = tmp_path / "pages"
    dossier.mkdir()
    (dossier / "p1.png").write_bytes(_PNG)
    cible = tmp_path / "ailleurs" / "c.yaml"
    assert main(["corpus", "scan", str(dossier), "-o", str(cible)]) != 0
    assert "dossier parent" in capsys.readouterr().err
    assert not cible.exists()
