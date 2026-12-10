"""NQA (SRU) des monographies du domaine public de l'échantillon du fonds.

    python notices.py echantillon-fonds.csv notices.csv [--delai 1.0]

Entrée : l'échantillon gelé le 2026-12-03 (wiki Gallica, livre « Rendu des
images », annexe). Garde NUMM, domaine public, statut pilote ou référence (les
cas limites ont un poids nul). Reprend un notices.csv existant.
"""

from __future__ import annotations

import argparse
import csv
import re
import urllib.parse
from pathlib import Path

from poli import BASE, Poli

CHAMPS_SRU = ("nqamoyen", "typedoc", "provenance")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("echantillon", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--delai", type=float, default=1.0)
    a = p.parse_args()

    with a.echantillon.open(encoding="utf-8") as f:
        lignes = [
            r
            for r in csv.DictReader(f)
            if r["case_type"] == "NUMM"
            and r["droits"] == "domaine public"
            and r["statut"] in ("pilote", "reference")
        ]
    faits: dict[str, dict[str, str]] = {}
    if a.sortie.exists():
        with a.sortie.open(encoding="utf-8") as f:
            faits = {r["ark"]: r for r in csv.DictReader(f)}

    client = Poli(a.delai)
    champs = list(lignes[0].keys()) + ["sru_statut", *CHAMPS_SRU]
    for i, r in enumerate(lignes, 1):
        if r["ark"] in faits:
            continue
        ident = r["ark"].rsplit("/", 1)[-1]
        q = urllib.parse.quote(f'dc.identifier all "{ident}"')
        url = (
            f"{BASE}/SRU?version=1.2&operation=searchRetrieve"
            f"&query={q}&maximumRecords=1"
        )
        statut, corps, _ = client.get(url)
        texte = corps.decode("utf-8", "replace")
        r["sru_statut"] = str(statut)
        for c in CHAMPS_SRU:
            m = re.search(rf"<{c}>([^<]*)</{c}>", texte)
            r[c] = m.group(1).strip() if m else ""
        faits[r["ark"]] = r
        if i % 25 == 0:
            print(f"{i}/{len(lignes)}", flush=True)
            _ecrire(a.sortie, champs, faits)
    _ecrire(a.sortie, champs, faits)
    print(len(faits), "notices ;", client.compte, "requêtes")


def _ecrire(chemin: Path, champs: list[str], faits: dict[str, dict[str, str]]) -> None:
    with chemin.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=champs, extrasaction="ignore")
        w.writeheader()
        w.writerows(faits.values())


if __name__ == "__main__":
    main()
