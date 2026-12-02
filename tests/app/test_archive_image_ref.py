"""Une archive rend la **référence image déclarée**, pas un chemin de son sac.

``RunDocumentResult.image_ref`` publie la référence que la spec déclare (relative à
la racine du run, ou une URL) — jamais un chemin absolu, jamais ``None`` quand une
image était déclarée (CLAUDE.md, D-094 : les images sont des références). ``seal``
range l'image sous ``objects/<sha>`` et réécrit l'``image_uri`` de la spec archivée ;
une re-notation ou une reproduction depuis l'archive doit pourtant rendre la
référence d'origine, lue dans l'archive elle-même (le ``RunResult`` scellé).
"""

from __future__ import annotations

from pathlib import Path

from cinoc.app import run
from cinoc.app.archive import Archive
from cinoc.app.resume import ResumeStore
from cinoc.domain.run_spec import RunSpec
from cinoc.evaluation.result import RunResult
from tests.app.test_resumed_units import _DOCS, _registry, _spec


def _refs(result: RunResult) -> dict[str, str | None]:
    return {d.document_id: d.image_ref for d in result.documents}


def _sealed(tmp_path: Path) -> tuple[RunSpec, RunResult, Archive]:
    folder = tmp_path / "corpus"
    spec = _spec(folder, _DOCS).model_copy(update={"run_id": "R1"})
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
    archive = Archive.seal(
        cache=store, spec=spec, result=result, destination=tmp_path / "archive"
    )
    return spec, result, archive


def test_the_run_publishes_the_declared_reference(tmp_path: Path) -> None:
    _, result, _ = _sealed(tmp_path)
    assert _refs(result) == {"p1": "p1.png", "p2": "p2.png"}


def test_a_metrological_reproduction_of_a_local_image_run_is_equal(
    tmp_path: Path,
) -> None:
    """Le contre-exemple de la campagne S30 : images **locales** relatives, un seul
    écart à la reproduction — ``image_ref`` valait la référence au run, ``None`` à la
    re-notation."""
    _, result, archive = _sealed(tmp_path)
    reproduced = archive.reproduce()
    assert _refs(reproduced) == _refs(result)


def test_a_rescore_publishes_the_declared_reference_not_a_bag_path(
    tmp_path: Path,
) -> None:
    _, result, archive = _sealed(tmp_path)
    rescored = archive.rescore()
    assert _refs(rescored) == {"p1": "p1.png", "p2": "p2.png"}
    assert not any(
        ref is not None and "objects" in ref for ref in _refs(rescored).values()
    )
