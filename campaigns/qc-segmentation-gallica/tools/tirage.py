"""Tirage stratifié et reproductible des documents du pilote.

    python tirage.py notices.csv tirage.csv [--n 100]

Strate = génération de rangement (G1-G4) × tranche de NQA. Les documents sans
OCR (NQA vide ou nul) sont comptés à part, pas tirés. Dans chaque strate, ordre
= MD5(numéro + graine) ; les strates sont servies tour à tour (une strate pauvre
est donc sur-représentée, ce qu'on veut). Poids = taille de la strate / documents
tirés dans la strate.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
from collections import Counter, defaultdict
from pathlib import Path

GRAINE = "cinoc-qcseg-gallica-pilote-1"
# Bornes basses des tranches de NQA (le NQA va jusqu'à 100 et au-delà).
TRANCHES = ((99.5, ">=99.5"), (98.0, "98-99.5"), (90.0, "90-98"), (0.0, "<90"))


def tranche(nqa: float) -> str:
    return next(nom for borne, nom in TRANCHES if nqa >= borne)


def cle(numero: str) -> str:
    return hashlib.md5(f"{numero}{GRAINE}".encode()).hexdigest()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("notices", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--n", type=int, default=100)
    a = p.parse_args()

    with a.notices.open(encoding="utf-8") as f:
        lignes = list(csv.DictReader(f))
    sans_ocr: Counter[str] = Counter()
    strates: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in lignes:
        try:
            nqa = float(r["nqamoyen"])
        except ValueError:
            nqa = 0.0
        if nqa <= 0:
            sans_ocr[r["generation"]] += 1
            continue
        r["tranche_nqa"] = tranche(nqa)
        r["strate"] = f"{r['generation']}|{r['tranche_nqa']}"
        strates[r["strate"]].append(r)
    for docs in strates.values():
        docs.sort(key=lambda r: cle(r["numero"]))

    pris: dict[str, int] = Counter()
    choisis: list[dict[str, str]] = []
    while len(choisis) < a.n:
        avance = False
        for s in sorted(strates):
            if len(choisis) >= a.n:
                break
            if pris[s] < len(strates[s]):
                choisis.append(strates[s][pris[s]])
                pris[s] += 1
                avance = True
        if not avance:
            break
    for r in choisis:
        s = r["strate"]
        r["poids_pilote"] = f"{len(strates[s]) / pris[s]:.3f}"
        r["rang"] = str(strates[s].index(r) + 1)

    champs = [
        "ark",
        "numero",
        "generation",
        "case_master",
        "case_periode",
        "nb_pages",
        "nqamoyen",
        "tranche_nqa",
        "strate",
        "rang",
        "poids_pilote",
        "titre",
    ]
    with a.sortie.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=champs, extrasaction="ignore")
        w.writeheader()
        w.writerows(choisis)
    print(
        f"{len(lignes)} notices ; sans OCR : {sum(sans_ocr.values())} "
        f"{dict(sorted(sans_ocr.items()))}"
    )
    for s in sorted(strates):
        print(f"  {s:18} fonds {len(strates[s]):4}  tirés {pris[s]:3}")
    print(len(choisis), "documents tirés")


if __name__ == "__main__":
    main()
