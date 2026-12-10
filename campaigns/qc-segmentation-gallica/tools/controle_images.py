"""Vérifie les signaux des dumps sur un tirage de pages, avec l'image D.

    python controle_images.py PAGES.csv INVENTAIRE.json DEST ZIP [ZIP ...] [--n 75]

Quatre groupes de n pages (une par document au plus dans un groupe, tirage MD5) :
`temoin` (page de texte quelconque), `chevauchement`, `lignes_larges`, `trou`.
Domaine public seulement, une requête à la fois, image D seulement. Écrit
DEST/controle.csv et DEST/apercus/ (pages où des lignes sont hors blocs).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path

from poli import BASE, Poli
from signaux import lire_alto_octets, signaux_image

GRAINE = "cinoc-qcseg-dumps-1"
GROUPES = {
    "temoin": lambda x: True,
    "chevauchement": lambda x: float(x["chevauchement_blocs"]) > 0.05,
    "lignes_larges": lambda x: int(x["lignes_larges_multicol"]) > 0,
    "trou": lambda x: float(x["trou_vertical"] or 0) > 0.2,
}


def _cle(groupe: str, x: dict[str, str]) -> str:
    return hashlib.md5(f"{groupe}/{x['doc']}/{x['vue']}{GRAINE}".encode()).hexdigest()


def tirer(pages: Path, arks: dict[str, dict], n: int) -> list[dict[str, str]]:
    # Meilleure page de chaque document par groupe, puis n documents.
    tetes: dict[str, dict[str, tuple[str, dict[str, str]]]] = {g: {} for g in GROUPES}
    taille = dict.fromkeys(GROUPES, 0)
    with pages.open(encoding="utf-8") as f:
        for x in csv.DictReader(f):
            if int(x["n_lignes"]) < 10 or x["doc"] not in arks:
                continue
            for g, test in GROUPES.items():
                if test(x):
                    taille[g] += 1
                    c = _cle(g, x)
                    if x["doc"] not in tetes[g] or c < tetes[g][x["doc"]][0]:
                        tetes[g][x["doc"]] = (c, x)
    out = []
    for g, d in tetes.items():
        print(f"{g} : {taille[g]} pages, {len(d)} documents", flush=True)
        ordre = sorted(
            d, key=lambda doc: hashlib.md5((doc + g + GRAINE).encode()).hexdigest()
        )
        out += [{"groupe": g, **d[doc][1]} for doc in ordre[:n]]
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("pages", type=Path)
    p.add_argument("inventaire", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("zips", type=Path, nargs="+")
    p.add_argument("--n", type=int, default=75)
    a = p.parse_args()
    inv = json.loads(a.inventaire.read_text(encoding="utf-8"))
    arks = {k: v for k, v in inv.items() if v["rights"] == "public domain"}
    choix = tirer(a.pages, arks, a.n)
    ou = {
        Path(i.filename).stem: (z, i)
        for z in map(zipfile.ZipFile, a.zips)
        for i in z.infolist()
        if i.filename.endswith(".zip")
    }
    (a.dest / "img").mkdir(parents=True, exist_ok=True)
    client = Poli(1.0)
    lignes = []
    for x in choix:
        ark, vue = arks[x["doc"]]["ark"], int(x["vue"])
        img = a.dest / "img" / f"{ark}-f{vue:04d}.jpg"
        if not img.exists():
            statut, corps, _ = client.get(f"{BASE}/ark:/12148/{ark}/f{vue}.highres")
            if statut != 200 or corps[:2] != b"\xff\xd8":
                print(f"[controle] {ark} f{vue} : statut {statut}", flush=True)
                continue
            img.write_bytes(corps)
        z, i = ou[x["doc"]]
        with zipfile.ZipFile(io.BytesIO(z.read(i))) as zz:
            nom = next(n for n in zz.namelist() if n.endswith(f"/ocr/X{vue:07d}.xml"))
            alto = lire_alto_octets(zz.read(nom))
        if alto is None:
            continue
        apercu = a.dest / "apercus" / f"{x['groupe']}-{ark}-f{vue:04d}.png"
        s = signaux_image(img, alto, apercu)
        if not (s.get("n_lignes_hors_blocs") or s.get("n_lignes_dans_illustration")):
            apercu.unlink(missing_ok=True)
        lignes.append({**x, "ark": ark, "nqamoyen": arks[x["doc"]]["nqamoyen"], **s})
    with (a.dest / "controle.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(dict.fromkeys(k for x in lignes for k in x)))
        w.writeheader()
        w.writerows(lignes)
    for g in GROUPES:
        xs = [int(x.get("n_lignes_hors_blocs", 0)) for x in lignes if x["groupe"] == g]
        print(f"{g} : {sum(v > 0 for v in xs)}/{len(xs)} pages avec ligne hors blocs")


if __name__ == "__main__":
    main()
