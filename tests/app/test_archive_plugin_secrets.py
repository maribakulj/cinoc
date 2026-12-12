"""Un secret qu'une brique **déclare** n'entre ni au manifeste ni dans l'archive.

Le filet des noms usuels (``token``, ``api_key``…) ne couvre pas un plugin qui
nomme son secret autrement : c'est sa déclaration (``Param(secret=True)``) qui fait
foi, au manifeste comme au scellement (D-404, F6). Une valeur secrète que le module
renverrait parmi ses réglages effectifs est masquée de même.
"""

from __future__ import annotations

from pathlib import Path

from cinoc.app import run
from cinoc.app.archive import Archive
from cinoc.app.modules import ModuleRegistry
from cinoc.app.resume import ResumeStore
from cinoc.pipeline.params import Param
from tests.app.test_resumed_units import _DOCS, _Ocr, _spec

_SECRET = "S3CRET-PLUGIN-VALUE"


class _PluginOcr(_Ocr):
    """Un moteur tiers dont le secret ne porte pas un nom usuel."""

    PARAMS = (
        Param("jeton_maison", "str", "Jeton", "Token", secret=True),
        Param("langue", "str", "Langue", "Language"),
    )

    def __init__(self, kwargs: dict[str, object]) -> None:
        self._kwargs = kwargs

    def effective_settings(self) -> dict[str, object]:
        # Un module négligent renvoie tout ce qu'il a reçu, secret compris.
        return dict(self._kwargs)


def _registry() -> ModuleRegistry:
    registry = ModuleRegistry()
    registry.register_builder("fakeocr", lambda kwargs: _PluginOcr(dict(kwargs)))
    return registry


def test_a_declared_secret_never_reaches_the_manifest_nor_the_archive(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "corpus"
    spec = _spec(folder, _DOCS).model_copy(
        update={
            "run_id": "R1",
            "adapter_kwargs": {
                "fakeocr:fra": {"jeton_maison": _SECRET, "langue": "fra"}
            },
        }
    )
    store = ResumeStore(tmp_path / "cache")
    result = run(
        spec,
        registry=_registry(),
        code_version="t",
        resume_store=store,
        mode="fresh",
        max_workers=1,
        paths_root=folder,
    )
    assert _SECRET not in result.manifest.model_dump_json()
    assert result.manifest.adapter_kwargs["fakeocr:fra"]["langue"] == "fra"

    Archive.seal(
        cache=store, spec=spec, result=result, destination=tmp_path / "archive"
    )
    leaks = [
        path.relative_to(tmp_path)
        for path in (tmp_path / "archive").rglob("*")
        if path.is_file() and _SECRET.encode() in path.read_bytes()
    ]
    assert leaks == []
