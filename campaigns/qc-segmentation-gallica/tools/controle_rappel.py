"""Rappel du signal « lignes hors blocs » sur des oublis fabriqués.

    python controle_rappel.py DEST

Sur chaque page avec image D, retire de l'ALTO un bloc de texte tiré au sort
(graine fixe) et regarde si le détecteur signale une ligne de plus. Un bloc
dont la zone reste couverte par un autre bloc est écarté : il n'est pas oublié.
"""

from __future__ import annotations

import csv
import random
import sys
from collections import defaultdict
from pathlib import Path

from signaux import GRAINE, lire_alto, signaux_image


def main() -> None:
    dest = Path(sys.argv[1])
    with (dest / "pages.csv").open(encoding="utf-8") as f:
        pages = [x for x in csv.DictReader(f) if x.get("n_lignes_hors_blocs")]
    alea = random.Random(GRAINE)
    bilan: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for x in pages:
        ident, vue = x["ident"], int(x["vue"])
        a = lire_alto(dest / ident / "alto" / f"f{vue:04d}.xml")
        if not a:
            continue
        blocs, lignes = a["blocs"], a["lignes"]
        choix = []
        for i, (nom, b) in enumerate(blocs):
            n = sum(1 for _, p in lignes if p == b)
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            couvert = any(
                j != i and c[0] <= cx <= c[2] and c[1] <= cy <= c[3]
                for j, (_, c) in enumerate(blocs)
            )
            if nom == "TextBlock" and n and not couvert:
                choix.append((i, n))
        if not choix:
            continue
        i, n = alea.choice(choix)
        avec = {**a, "blocs": [b for j, b in enumerate(blocs) if j != i]}
        s = signaux_image(dest / ident / "img" / f"f{vue:04d}.jpg", avec, None)
        vu = int(s["n_lignes_hors_blocs"]) > int(x["n_lignes_hors_blocs"])
        taille = "1 ligne" if n == 1 else "2-3 lignes" if n <= 3 else "4 lignes et +"
        for cle in (taille, f"génération {x['generation']}", "total"):
            bilan[cle][0] += vu
            bilan[cle][1] += 1
    for cle, (v, t) in sorted(bilan.items()):
        print(f"{cle} : {v}/{t} = {v / t:.0%}")


if __name__ == "__main__":
    main()
