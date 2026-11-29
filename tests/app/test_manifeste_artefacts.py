"""Le dossier du cache et le manifeste d'un run : deux objets (K4).

Le workspace d'un run est un dossier temporaire, effacé à la sortie ; le cache
conserve les sorties. Le manifeste ne désigne plus le cache comme l'archive du
run (``artifacts_dir`` retiré) : l'archive est un sac scellé, ``cinoc archive``.
"""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from cinoc.app.resume import ResumeStore


def test_le_store_expose_son_dossier(tmp_path: Path) -> None:
    store = ResumeStore(tmp_path / "reprise")
    assert store.base_dir == tmp_path / "reprise"
    assert store.base_dir.is_dir()


def test_le_store_copie_les_fichiers_hors_du_workspace(tmp_path: Path) -> None:
    """La propriété qui rend tout le reste possible, et qui n'était nommée nulle
    part : ``commit`` **copie** (en blobs adressés par SHA-256), il ne référence
    pas.

    Un run dont le workspace a disparu garde donc ses sorties.
    """
    from cinoc.domain.artifacts import Artifact, ArtifactType
    from cinoc.domain.pipeline import PipelineStep
    from cinoc.pipeline.fingerprint import ModuleIdentity, StepDefinition
    from cinoc.pipeline.types import StepRecord

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    sortie = workspace / "page.txt"
    sortie.write_text("le texte produit", encoding="utf-8")
    store = ResumeStore(tmp_path / "reprise")
    store.commit(
        StepRecord(
            step_id="ocr",
            outcome="ok",
            artifacts={
                ArtifactType.RAW_TEXT: Artifact(
                    id="d:p:raw_text",
                    document_id="d",
                    type=ArtifactType.RAW_TEXT,
                    uri=str(sortie),
                )
            },
            definition=StepDefinition.of(
                PipelineStep(
                    id="ocr",
                    kind="ocr",
                    adapter_name="x",
                    input_types=(ArtifactType.IMAGE,),
                    output_types=(ArtifactType.RAW_TEXT,),
                ),
                ModuleIdentity("1"),
            ),
            lookup_key="cle",
            produced_in=("run", 0),
        )
    )
    # Le workspace disparaît, comme à la fin d'un vrai run.
    shutil.rmtree(workspace)

    charge = store.lookup("cle")
    assert charge is not None
    conserve = charge.artifacts[ArtifactType.RAW_TEXT]
    assert conserve.uri is not None
    assert Path(conserve.uri).read_text(encoding="utf-8") == "le texte produit"
    assert Path(conserve.uri).parent == store.base_dir / "blobs"


def test_le_manifeste_ne_porte_plus_le_dossier() -> None:
    """K4 : le cache n'est pas l'archive du run. ``artifacts_dir`` est retiré du
    manifeste (inversion prescrite par CONTRATS.md, tranche 3) : un champ inconnu est
    refusé, il ne désigne plus rien."""
    from cinoc.domain.run import RunManifest

    assert "artifacts_dir" not in RunManifest.model_fields
    horodatage = datetime(2026, 1, 1, tzinfo=UTC)
    with pytest.raises(ValidationError):
        RunManifest(
            run_id="r", corpus_name="c", n_documents=1, code_version="1.0",
            started_at=horodatage, completed_at=horodatage,
            artifacts_dir="/quelque/part",  # type: ignore[call-arg]
        )
