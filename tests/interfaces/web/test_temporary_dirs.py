"""Une application web ne laisse aucun dossier temporaire derrière elle."""

from __future__ import annotations

import gc
import tempfile
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from cinoc.interfaces.web.app import create_app


@pytest.mark.parametrize("public", [False, True])
def test_temporary_dirs_die_with_the_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, public: bool
) -> None:
    temp_root = tmp_path / "temp"
    temp_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp_root))

    app = create_app(
        reports_dir=tmp_path / "reports",
        data_dir=tmp_path / "data",
        public_mode=public,
    )
    created = {path.name.rsplit("-", 1)[0] for path in temp_root.iterdir()}
    expected = {"cinoc-seg"}
    if public:
        expected |= {"cinoc-alto", "cinoc-uploads"}
    assert created == expected

    del app
    gc.collect()
    assert list(temp_root.iterdir()) == []


def test_explicit_uploads_dir_survives_the_app(tmp_path: Path) -> None:
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    app = create_app(
        reports_dir=tmp_path / "reports",
        data_dir=tmp_path / "data",
        uploads_dir=uploads,
        public_mode=True,
    )
    del app
    gc.collect()
    assert uploads.is_dir()
