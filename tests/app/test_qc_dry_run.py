"""Essai à blanc de la campagne de contrôle de segmentation, de bout en bout, par la
CLI comme la lancerait le mainteneur (QC segmentation Q12, D-334) : un mini-corpus
rangé à la main → ``cinoc corpus qc`` → ``--check`` → le run (cinq chaînes, tri,
``--workers 2``, ``--resume-dir``) → rapport, JSON, CSV ; puis une **interruption**
(une partie des étapes perdues du cache) et la **reprise**, qui refait le manquant,
relit le reste et rend les mêmes chiffres (plan § 4.1).

Tesseract réel (le reconnaisseur et le segmenteur par défaut) : sauté sans son
binaire. Les pages portent du texte dessiné, pour que les chaînes lisent quelque
chose."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from tests.app.test_qc_corpus import _alto

#: En CI (job ``test``, Linux), ``CINOC_REQUIRE_TESSERACT=1`` : le binaire DOIT être
#: là — un essai à blanc qui saute en silence ne prouve rien (comme
#: ``CINOC_REQUIRE_SAKNUSSEMM``).
pytestmark = pytest.mark.skipif(
    shutil.which("tesseract") is None and not os.environ.get("CINOC_REQUIRE_TESSERACT"),
    reason="Tesseract requis (essai à blanc réel)",
)


#: Avec Tesseract (ou en CI, où il est exigé), toutes les unités réussissent : 0 ;
#: sans lui (essai local de la seule mécanique), ses chaînes échouent : 3.
_EXIT = (
    (0,)
    if shutil.which("tesseract") or os.environ.get("CINOC_REQUIRE_TESSERACT")
    else (0, 3)
)

_LINES = ((100, 100, 800, 60), (100, 200, 800, 60), (100, 300, 800, 60))
_TEXT = ("LA MER EST GRANDE", "LE CIEL EST BLEU", "UN CHAMP DE BLE")


def _alto_text(
    lines: tuple[tuple[int, int, int, int], ...], texts: tuple[str, ...]
) -> str:
    xml = _alto(1000, 500, lines)
    for k, text in enumerate(texts, start=1):
        xml = xml.replace(f'CONTENT="ligne{k}"', f'CONTENT="{text}"')
    return xml


def _corpus(folder: Path) -> None:
    from PIL import Image, ImageDraw

    folder.mkdir()
    for i in range(3):
        image = Image.new("L", (1000, 500), 255)
        draw = ImageDraw.Draw(image)
        for (x, y, _, _), text in zip(_LINES, _TEXT, strict=True):
            draw.text((x, y + 10), text, fill=0, font_size=40)
        image.save(folder / f"p{i}.png")
        kept = _LINES if i else _LINES[:2]  # p0 : Gallica a perdu une ligne
        (folder / f"p{i}.xml").write_text(_alto_text(kept, _TEXT), encoding="utf-8")
        truth = tuple((x, y + 8, w, h) for x, y, w, h in _LINES)
        (folder / f"p{i}.gt.xml").write_text(_alto_text(truth, _TEXT), encoding="utf-8")


def _scores(path: Path) -> list[tuple[str, str, str, float | None]]:
    result = json.loads(path.read_text(encoding="utf-8"))
    return sorted(
        (d["pipeline"], d["document_id"], s["metric"], s["value"])
        for d in result["documents"]
        for s in d["scores"]
    )


def test_a_campaign_runs_end_to_end_and_resumes_after_an_interruption(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from cinoc.interfaces.cli import main

    folder = tmp_path / "corpus"
    _corpus(folder)
    assert main(["corpus", "qc", str(folder)]) == 0
    spec = folder / "corpus.yaml"
    assert spec.exists() and (folder / "corpus.controle.json").exists()
    campaign = [
        "run", str(spec), "--qc-segmentation",
        "--set", "reco.lang=eng", "--set", "seg.lang=eng",
        "--triage-threshold", "2", "--triage-confidence", "0.95",
    ]  # fmt: skip
    assert main([*campaign, "--check"]) == 0
    assert "Rien n'a été exécuté" in capsys.readouterr().out

    cache = tmp_path / "cache"
    first = [
        *campaign, "--workers", "2", "--resume-dir", str(cache),
        "--json", str(tmp_path / "a.json"), "--csv", str(tmp_path / "a.csv"),
        "-o", str(tmp_path / "a.html"),
    ]  # fmt: skip
    assert main(first) in _EXIT
    for name in ("a.json", "a.csv", "a.regions.csv", "a.pages.csv", "a.html"):
        assert (tmp_path / name).stat().st_size > 0, name
    result = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    kinds = {a["payload"]["kind"] for a in result["analyses"]}
    assert {"region_attribution", "segmentation_triage"} <= kinds
    assert {d["pipeline"].split(" ")[0] for d in result["documents"]} >= {
        "qc_g0", "qc_gg", "qc_vv",
    }  # fmt: skip

    # Interruption : la moitié des étapes n'a jamais été enregistrée.
    records = sorted((cache / "records").glob("*.json"))
    assert len(records) >= 10
    for record in records[::2]:
        record.unlink()
    capsys.readouterr()
    again = [
        *campaign, "--workers", "2", "--resume-dir", str(cache),
        "--json", str(tmp_path / "b.json"),
    ]  # fmt: skip
    assert main(again) in _EXIT
    progress = capsys.readouterr().err
    assert "relue de l'archive" in progress
    assert _scores(tmp_path / "b.json") == _scores(tmp_path / "a.json")
