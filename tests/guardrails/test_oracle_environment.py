"""dinglehopper est importable **dans l'environnement des oracles** (K4).

Même contrat que ``saknussemm`` pour le job ``oracle`` : un oracle installé mais
inimportable ferait sauter ses tests, job vert sur rien. dinglehopper ne s'importe
**pas** dans le processus de pytest (OCR-D tire ``ocrd-fork-bagit``, qui fournit le
module ``bagit`` de Cinoc) : le test le fait importer par le venv d'oracles
(``CINOC_ORACLE_PYTHON``), par sous-processus.
"""

from __future__ import annotations

import os

import pytest

from tests.evaluation import _oracle_env

#: Posée par le job CI ``oracle`` après l'installation des oracles (D-290).
_ORACLES_REQUIS = "CINOC_REQUIRE_ORACLES"


@pytest.mark.oracle
@pytest.mark.parametrize(
    "module",
    [
        "dinglehopper.ocr_files",
        "dinglehopper.character_error_rate",
        "dinglehopper.word_error_rate",
    ],
)
def test_dinglehopper_is_importable_in_the_oracle_environment(module: str) -> None:
    if not os.environ.get(_ORACLES_REQUIS):
        pytest.skip(f"{_ORACLES_REQUIS} non posée : hors du job CI oracle.")
    assert _oracle_env.call("import", module=module) is True
