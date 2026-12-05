"""``cinoc corpus qc`` (QC segmentation, Q2, D-318) : le corpus lu en place, son YAML
relu par le chargeur de run, le contrôle écrit à côté et résumé — rien d'écarté en
silence."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from cinoc.app.loader import load_corpus_spec
from cinoc.interfaces.cli import main

_NS = "http://www.loc.gov/standards/alto/ns-v4#"


def _alto(height: int, dy: int) -> str:
    return (
        f'<alto xmlns="{_NS}"><Layout><Page ID="P1" WIDTH="1000" HEIGHT="{height}">'
        '<PrintSpace><TextBlock ID="B1" HPOS="90" VPOS="90" WIDTH="820" HEIGHT="80">'
        f'<TextLine ID="L1" HPOS="100" VPOS="{100 + dy}" WIDTH="800" HEIGHT="40">'
        '<String CONTENT="texte"/></TextLine></TextBlock></PrintSpace></Page>'
        "</Layout></alto>"
    )


def test_qc_writes_the_corpus_and_its_control(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pages = tmp_path / "pages"
    pages.mkdir()
    for name, truth_height in (("bon", 1500), ("tronque", 1200)):
        Image.new("L", (1000, 1500), 255).save(pages / f"{name}.png")
        (pages / f"{name}.xml").write_text(_alto(1500, 0), encoding="utf-8")
        (pages / f"{name}.gt.xml").write_text(_alto(truth_height, 15), encoding="utf-8")
    (pages / "meta.csv").write_text(
        "document,ark,stratum\nbon,bpt6k1,monographie\ntronque,bpt6k1,monographie\n",
        encoding="utf-8",
    )
    sortie = tmp_path / "corpus.yaml"
    code = main(
        [
            "corpus",
            "qc",
            str(pages),
            "--metadata",
            str(pages / "meta.csv"),
            "--output",
            str(sortie),
        ]
    )
    assert code == 0
    corpus = load_corpus_spec(sortie)
    (document,) = corpus.documents
    assert document.id == "bon" and document.cluster == "bpt6k1"
    controle = json.loads((tmp_path / "corpus.controle.json").read_text("utf-8"))
    assert controle["retenus"] == 1
    assert [e["motif"] for e in controle["exclus"]] == ["frame_mismatch"]
    out = capsys.readouterr().out
    assert "1 page(s) exclue(s) : frame_mismatch 1" in out
