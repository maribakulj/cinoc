"""La page décodée une fois pour toutes ses lignes (QC segmentation Q10b, D-332) :
mêmes découpes qu'avant, un fichier changé est relu, et le cache reste borné."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

from cinoc.adapters.layout import crop  # noqa: E402
from cinoc.domain.artifacts import Artifact, ArtifactType  # noqa: E402
from cinoc.pipeline.types import RunContext  # noqa: E402


def _context(tmp_path: Path) -> RunContext:
    return RunContext(
        document_id="d", workspace_uri=str(tmp_path), code_version="1",
        pipeline_name="p",
    )  # fmt: skip


def _image(path: Path, shade: int) -> Artifact:
    Image.new("L", (100, 100), shade).save(path)
    return Artifact(
        id=path.name, document_id="d", type=ArtifactType.IMAGE, uri=str(path)
    )


def _pixel(artifact: Artifact) -> int:
    with Image.open(artifact.uri) as image:
        return int(image.getpixel((0, 0)))


def test_lines_of_a_page_are_cut_from_one_decoded_image(tmp_path: Path) -> None:
    crop._PAGES.clear()
    page = _image(tmp_path / "p.png", 40)
    a = crop.crop_region(page, (0.0, 0.0, 1.0, 0.5), "L1", _context(tmp_path))
    b = crop.crop_region(page, (0.0, 0.5, 1.0, 1.0), "L2", _context(tmp_path))
    assert len(crop._PAGES) == 1
    assert (_pixel(a), _pixel(b)) == (40, 40)
    with Image.open(a.uri) as image:
        assert image.size == (100, 50)


def test_a_changed_file_is_decoded_again(tmp_path: Path) -> None:
    crop._PAGES.clear()
    path = tmp_path / "p.png"
    page = _image(path, 40)
    crop.crop_region(page, (0, 0, 1, 1), "L1", _context(tmp_path))
    _image(path, 200)
    later = os.stat(path).st_mtime_ns + 1_000_000_000
    os.utime(path, ns=(later, later))
    again = crop.crop_region(page, (0, 0, 1, 1), "L1", _context(tmp_path))
    assert _pixel(again) == 200


def test_the_cache_keeps_only_the_last_pages(tmp_path: Path) -> None:
    crop._PAGES.clear()
    for k in range(crop.CACHED_PAGES + 3):
        page = _image(tmp_path / f"p{k}.png", k)
        crop.crop_region(page, (0, 0, 1, 1), f"L{k}", _context(tmp_path))
    assert len(crop._PAGES) == crop.CACHED_PAGES
    assert str(tmp_path / "p0.png") not in {key[0] for key in crop._PAGES}
