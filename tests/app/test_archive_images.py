"""L'image d'une page n'est **pas** copiée dans l'archive (K3, tranche 2).

L'archive d'avant rangeait l'image de chaque page sous ``images/<sha256>`` (D20 du
pilote D-281), parce que les entrées initiales y figuraient comme une étape.
Elles n'en sont pas une : ce sont les ``unit_inputs`` de la première étape
(``CONTRATS.md`` § 2.2, « Records sur disque » : aucun record pour les entrées
initiales). L'image entre dans la **clé** de l'étape qui la lit (son SHA-256), et
l'archive ne garde que ce que les étapes ont produit.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cinoc.app.orchestrator import run
from cinoc.app.resume import RECORDS_DIR, ResumeStore
from cinoc.domain.pipeline import PipelineSpec
from cinoc.domain.run_spec import RunSpec
from tests.app.test_resume import _registry, _spec

_IMAGE = b"\x89PNG fake"


def _two_pipelines(tmp_path: Path) -> RunSpec:
    """La spec de ``test_resume``, son pipeline dédoublé (même image lue deux fois)."""
    spec = _spec(tmp_path)
    (pipeline,) = spec.pipelines
    twin = PipelineSpec.model_validate({**pipeline.model_dump(), "name": "p2"})
    return spec.model_copy(update={"pipelines": (pipeline, twin)})


def _copies(archive: Path) -> list[Path]:
    return [p for p in archive.rglob("*") if p.is_file() and p.read_bytes() == _IMAGE]


def _cer(result: object) -> dict[str, float | None]:
    return {
        p.pipeline: next(
            s.value
            for s in result.principal_aggregate(p)  # type: ignore[attr-defined]
            if s.metric == "cer"
        )
        for p in result.pipelines  # type: ignore[attr-defined]
    }


def test_the_page_image_is_not_copied_into_the_archive(tmp_path: Path) -> None:
    calls: list[str] = []
    store = ResumeStore(tmp_path / "archive")
    spec = _two_pipelines(tmp_path)

    first = run(
        spec,
        registry=_registry(calls),
        code_version="1.0",
        resume_store=store,
        mode="resume",
        max_workers=1,
    )

    # Les deux pipelines ont la même définition d'étape ET lisent la même page,
    # mais un record n'est jamais partagé entre pipelines (le nom du pipeline est
    # dans la clé) : le moteur tourne une fois par pipeline.
    assert calls == ["d1", "d1"]
    assert _copies(store.base_dir) == []
    second = run(
        spec,
        registry=_registry(calls),
        code_version="1.0",
        resume_store=store,
        mode="rescore",
    )
    assert calls == ["d1", "d1"]  # rescore n'exécute rien
    assert _cer(second) == _cer(first)


@pytest.mark.parametrize("uri", ["../../hors.txt", "blobs/../../hors.txt"])
def test_an_archived_file_outside_the_archive_is_not_read(
    tmp_path: Path, uri: str
) -> None:
    """Une archive se télécharge : un nom relatif qui sort de l'archive n'est
    pas suivi — l'étape est incomplète, donc ré-exécutée (en ``rescore`` :
    refusée)."""
    store = ResumeStore(tmp_path / "archive")
    spec = _two_pipelines(tmp_path)
    run(
        spec,
        registry=_registry([]),
        code_version="1.0",
        resume_store=store,
        mode="resume",
    )
    (tmp_path / "hors.txt").write_bytes(b"abcd")
    record = next((store.base_dir / RECORDS_DIR).glob("*.json"))
    data = json.loads(record.read_bytes())
    data["artifacts"]["raw_text"]["uri"] = uri
    record.write_text(json.dumps(data), encoding="utf-8")

    assert store.lookup(record.stem) is None
