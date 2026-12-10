"""Signaux ALTO (sans image) sur les zips METS/ALTO de Num_Datasets.

    python dumps.py SORTIE.csv ZIP [ZIP ...] [--max-docs N]

Lit chaque zip imbriqué (<n>.zip → <n>/ocr/X*.xml) sans rien extraire et ajoute
une ligne par page à SORTIE.csv. Reprend où il s'est arrêté : un document n'est
écrit qu'une fois complet, et sauté s'il est déjà dans SORTIE.docs.csv.

Signal propre aux dumps : `trou_vertical`, la plus haute bande sans aucun bloc à
l'intérieur de la zone de texte habituelle du document (médiane des bords haut et
bas des blocs), en part de cette zone. Fin de chapitre, page de titre et planche en
donnent aussi : c'est un tri, pas un verdict.
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import statistics
import zipfile
from pathlib import Path

from signaux import lire_alto_octets, signaux_alto

PAGE = re.compile(r"/ocr/X(\d+)\.xml$")
CHAMPS = [
    "doc", "vue", "page_w", "page_h", "classe_page", "n_blocs_texte",
    "n_illustrations", "n_lignes", "n_mots", "wc_moyen", "part_mots_wc_faible",
    "couverture_blocs", "chevauchement_blocs", "multi_colonnes",
    "lignes_larges_multicol", "lignes_hors_bloc", "trou_vertical",
]  # fmt: skip
CHAMPS_DOC = ["doc", "zip", "pages", "illisibles", "date", "reglage", "moteur"]


def _entete(b: bytes) -> dict[str, str]:
    def un(balise: bytes) -> str:
        m = re.search(rb"<(?:\w+:)?" + balise + rb">([^<]*)<", b[:20000])
        return m.group(1).decode("latin-1").strip() if m else ""

    return {
        "date": un(b"processingDateTime"),
        "reglage": un(b"processingStepSettings"),
        "moteur": f"{un(b'softwareName')} {un(b'softwareVersion')}".strip(),
    }


def _trou(boites: list[tuple[float, ...]], haut: float, bas: float) -> float:
    if bas <= haut:
        return 0.0
    y, trou = haut, 0.0
    for b in sorted(boites, key=lambda b: b[1]):
        trou = max(trou, min(b[1], bas) - y)
        y = max(y, b[3])
    return round(max(trou, bas - y, 0.0) / (bas - haut), 4)


def document(z: zipfile.ZipFile, doc: str) -> tuple[list[dict[str, object]], dict]:
    vues = sorted((int(m.group(1)), n) for n in z.namelist() if (m := PAGE.search(n)))
    lignes: list[dict[str, object]] = []
    geo: list[list[tuple[float, ...]]] = []
    entete: dict[str, str] = {}
    illisibles = 0
    for vue, nom in vues:
        brut = z.read(nom)
        try:
            a = lire_alto_octets(brut)
        except Exception as e:  # noqa: BLE001 — un fichier abîmé n'arrête pas le lot
            print(f"[dumps] {nom} illisible : {e}", flush=True)
            a = None
        if a is None:
            illisibles += 1
            continue
        if not entete.get("date") or vue == vues[len(vues) // 2][0]:
            entete = _entete(brut)
        s = signaux_alto(a)
        lignes.append({"doc": doc, "vue": vue, "page_w": a["w"], "page_h": a["h"], **s})
        geo.append([b for _, b in a["blocs"]])
    pleines = [g for g, x in zip(geo, lignes, strict=True) if int(x["n_lignes"]) >= 10]
    if pleines:
        haut = statistics.median(min(b[1] for b in g) for g in pleines)
        bas = statistics.median(max(b[3] for b in g) for g in pleines)
        for g, x in zip(geo, lignes, strict=True):
            x["trou_vertical"] = _trou(g, haut, bas)
    return lignes, {"pages": len(vues), "illisibles": illisibles, **entete}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("sortie", type=Path)
    p.add_argument("zips", type=Path, nargs="+")
    p.add_argument("--max-docs", type=int, default=0)
    a = p.parse_args()
    f_docs = a.sortie.with_suffix(".docs.csv")
    faits: set[str] = set()
    if f_docs.exists():
        with f_docs.open(encoding="utf-8") as f:
            faits = {r["doc"] for r in csv.DictReader(f)}
    neuf = not f_docs.exists()
    n = 0
    with (
        a.sortie.open("a", newline="", encoding="utf-8") as fp,
        f_docs.open("a", newline="", encoding="utf-8") as fd,
    ):
        wp = csv.DictWriter(fp, CHAMPS)
        wd = csv.DictWriter(fd, CHAMPS_DOC)
        if neuf:
            wp.writeheader()
            wd.writeheader()
        for chemin in a.zips:
            with zipfile.ZipFile(chemin) as grand:
                for i in grand.infolist():
                    doc = Path(i.filename).stem
                    if not i.filename.endswith(".zip") or doc in faits:
                        continue
                    if a.max_docs and n >= a.max_docs:
                        return
                    try:
                        with zipfile.ZipFile(io.BytesIO(grand.read(i))) as z:
                            pages, info = document(z, doc)
                    except zipfile.BadZipFile as e:
                        print(f"[dumps] {i.filename} : {e}", flush=True)
                        pages, info = [], {"pages": -1, "illisibles": 0}
                    wp.writerows(pages)
                    fp.flush()
                    wd.writerow({"doc": doc, "zip": chemin.name, **info})
                    fd.flush()
                    n += 1
                    if n % 25 == 0:
                        print(n, "documents", flush=True)


if __name__ == "__main__":
    main()
