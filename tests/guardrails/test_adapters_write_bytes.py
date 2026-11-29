"""Un adaptateur écrit ses fichiers **en octets** (CONTRATS.md, empreinte déclarée).

Sous Windows ``Path.write_text`` traduit ``\\n`` en ``\\r\\n`` : le fichier ne
contient plus les octets dont le module déclare l'empreinte, et le cache refuse
l'artefact (``ArtifactIntegrityError``). Un adaptateur écrit donc ``write_bytes``
(``texte.encode("utf-8")``) : mêmes octets sur toutes les plateformes.
"""

from __future__ import annotations

import ast
from pathlib import Path

import cinoc

ADAPTERS = Path(next(iter(cinoc.__path__))) / "adapters"


def test_no_adapter_writes_text_through_a_platform_dependent_translation() -> None:
    offenders = []
    for path in sorted(ADAPTERS.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "write_text"
            ):
                offenders.append(f"{path.relative_to(ADAPTERS)}:{node.lineno}")
    assert not offenders, (
        f"write_text dans les adaptateurs (utiliser write_bytes) : {offenders}"
    )
