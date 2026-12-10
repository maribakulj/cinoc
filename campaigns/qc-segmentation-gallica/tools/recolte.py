"""Récolte à faible débit : manifeste, ALTO et images D des documents tirés.

    python recolte.py tirage.csv DEST [--pages 20] [--images 5] [--delai 1.0]

Par document : le manifeste IIIF v2 (vues et dimensions), l'ALTO de `--pages`
vues tirées par MD5 (`RequestDigitalElement`, fichier lu sur disque côté
Gallica), et l'image D de `--images` d'entre elles (`.highres` : JPEG de
1024 px préparé d'avance dans ZFNR ; jamais de pleine résolution, qui ferait
fabriquer le JP2 à partir du master). Reprend là où elle s'est arrêtée ;
journal d'une ligne JSON par requête dans DEST/recolte.jsonl.

DEST/<ident>/manifest.json, alto/f0012.xml, img/f0012.jpg
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import time
from pathlib import Path

from poli import BASE, Poli

GRAINE = "cinoc-qcseg-gallica-pilote-1"


def vues_tirees(ident: str, n_vues: int, k: int) -> list[int]:
    def cle(v: int) -> str:
        return hashlib.md5(f"{ident}/f{v}{GRAINE}".encode()).hexdigest()

    return sorted(range(1, n_vues + 1), key=cle)[:k]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("tirage", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("--pages", type=int, default=20)
    p.add_argument("--images", type=int, default=5)
    p.add_argument("--delai", type=float, default=1.0)
    p.add_argument(
        "--delai-alto",
        type=float,
        default=16.0,
        help="intervalle minimal entre deux ALTO : le serveur en refuse (429) "
        "au-delà d'environ 5 par 80 s",
    )
    a = p.parse_args()

    with a.tirage.open(encoding="utf-8") as f:
        docs = list(csv.DictReader(f))
    client = Poli(a.delai)
    journal = (a.dest / "recolte.jsonl").open("a", encoding="utf-8")
    derniere_alto = [0.0]

    def obtenir(url: str, cible: Path, ident: str, vue: int, nature: str) -> bool:
        if cible.exists():
            return True
        if nature == "alto":
            attente = a.delai_alto - (time.monotonic() - derniere_alto[0])
            if attente > 0:
                time.sleep(attente)
        statut, corps, duree = client.get(url)
        if nature == "alto":
            derniere_alto[0] = time.monotonic()
        ok = statut == 200 and bool(corps)
        if nature == "alto":
            ok = ok and corps.lstrip()[:5] == b"<?xml"
        if ok:
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_bytes(corps)
        journal.write(
            json.dumps(
                {
                    "t": round(time.time()),
                    "ident": ident,
                    "vue": vue,
                    "nature": nature,
                    "statut": statut,
                    "essais": client.essais_derniere,
                    "ok": ok,
                    "octets": len(corps),
                    "duree": round(duree, 2),
                }
            )
            + "\n"
        )
        journal.flush()
        return ok

    for i, d in enumerate(docs, 1):
        ident = d["ark"].rsplit("/", 1)[-1]
        dossier = a.dest / ident
        man = dossier / "manifest.json"
        if not obtenir(
            f"{BASE}/iiif/ark:/12148/{ident}/manifest.json", man, ident, 0, "manifest"
        ):
            continue
        canvases = json.loads(man.read_bytes())["sequences"][0]["canvases"]
        vues = vues_tirees(ident, len(canvases), a.pages)
        for rang, v in enumerate(vues):
            url = f"{BASE}/RequestDigitalElement?O={ident}&E=ALTO&Deb={v}"
            obtenir(url, dossier / "alto" / f"f{v:04d}.xml", ident, v, "alto")
            if rang < a.images:
                url = f"{BASE}/ark:/12148/{ident}/f{v}.highres"
                obtenir(url, dossier / "img" / f"f{v:04d}.jpg", ident, v, "image")
        print(
            f"{i}/{len(docs)} {ident} ({len(canvases)} vues) — "
            f"{client.compte} requêtes",
            flush=True,
        )
    journal.close()


if __name__ == "__main__":
    main()
