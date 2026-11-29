"""``--repeat`` et ``--resume-dir`` ensemble : une archive, une clé par répétition.

Les deux options s'excluaient — « rejouer un cache mesurerait le cache ». Mais
une campagne publiée (P5h) doit **et** répéter un moteur stochastique cinq fois
**et** archiver chaque sortie pour qu'un tiers la re-note : sans archive, les
répétitions ne se re-notent pas. Toutes archivent dans le **même** dossier :
l'indice de répétition entre dans la clé de chaque étape (``lookup_key``), donc
aucune ne relit une autre — ``repetition_dir`` n'est plus le seul garde-fou —, et
la même commande en ``--offline`` re-note les cinq.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from cinoc.interfaces.cli import main

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def _config(tmp_path: Path) -> str:
    shutil.copytree(EXAMPLES, tmp_path / "examples")
    for gt in (tmp_path / "examples" / "corpus").glob("*.gt.txt"):
        stem = gt.name.removesuffix(".gt.txt")
        (gt.parent / f"{stem}.png").write_bytes(b"png:" + stem.encode())
    return str(tmp_path / "examples" / "config.yaml")


def _keys(archive: Path) -> dict[str, set[str]]:
    """``{étape : clés des records}`` de l'archive : un fichier par record."""
    keys: dict[str, set[str]] = {}
    for record in (archive / "records").glob("*.json"):
        data = json.loads(record.read_text(encoding="utf-8"))
        keys.setdefault(data["step_id"], set()).add(data["lookup_key"])
    return keys


def test_each_repetition_has_its_own_keys_in_the_same_folder(tmp_path: Path) -> None:
    config = _config(tmp_path)
    archive = tmp_path / "archive"
    report = tmp_path / "r.html"
    base = ["run", config, "--resume-dir", str(archive), "-o", str(report)]

    assert main([*base, "--repeat", "2"]) == 0

    # Un seul dossier ; deux clés par (pipeline, document, étape), une par
    # répétition : 2 moteurs × 5 pages × 2 répétitions.
    assert sorted(p.name for p in archive.iterdir()) == [
        "binaries.json",
        "blobs",
        "cache.json",
        "records",
    ]
    keys = _keys(archive)
    assert keys and {s: len(k) for s, k in keys.items()} == {"ocr": 20}
    first = json.loads(Path(f"{report}.variance.json").read_text(encoding="utf-8"))

    assert main([*base, "--repeat", "2", "--offline"]) == 0

    again = json.loads(Path(f"{report}.variance.json").read_text(encoding="utf-8"))
    assert again == first


def test_an_offline_repeat_needs_every_repetition(tmp_path: Path) -> None:
    config = _config(tmp_path)
    archive = tmp_path / "archive"
    base = ["run", config, "--resume-dir", str(archive), "-o", str(tmp_path / "r.html")]
    assert main([*base, "--repeat", "1"]) == 0

    # L'archive n'a que la répétition 0 : re-noter deux répétitions manque la 1.
    assert main([*base, "--repeat", "2", "--offline"]) == 1
