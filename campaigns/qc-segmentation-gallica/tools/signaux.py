"""Signaux sans vérité terrain sur l'ALTO Gallica récolté, et rapport du pilote.

    python signaux.py tirage.csv DEST [--apercus 40]

Écrit DEST/pages.csv, DEST/documents.csv, DEST/selection-annotation.csv,
DEST/rapport.md et DEST/apercus/*.png (blocs ALTO en vert, encre hors blocs en
rouge). Ne juge rien : il signale. Le seuil d'un « vrai » oubli se calibre sur
les pages annotées.

Signal principal (pages avec image D) : part de l'encre qui n'est couverte par
aucun bloc ALTO (TextBlock, Illustration, GraphicalElement, marges comprises).
Encre = pixels sous le seuil d'Otsu ; on écarte un cadre de 3 % (bords du
scan) et la mention de source incrustée en bas à droite de l'image D.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import statistics
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

from cinoc.formats._xml import safe_parse_xml

GRAINE = "cinoc-qcseg-gallica-pilote-1"
BLOCS = {"TextBlock", "Illustration", "GraphicalElement"}
GRILLE = (16, 24)  # colonnes, rangées
DILATATION = 6  # px à l'échelle de l'image D
Boite = tuple[float, float, float, float]  # x0, y0, x1, y1


def _nom(el: object) -> str:
    tag = getattr(el, "tag", "")
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _boite(el: object) -> Boite | None:
    g = el.get
    try:
        x, y = float(g("HPOS")), float(g("VPOS"))
        return x, y, x + float(g("WIDTH")), y + float(g("HEIGHT"))
    except (TypeError, ValueError):
        return None


def lire_alto(chemin: Path) -> dict[str, object] | None:
    racine = safe_parse_xml(chemin.read_bytes())
    if racine is None:
        return None
    page = next((e for e in racine.iter() if _nom(e) == "Page"), None)
    if page is None:
        return None
    blocs: list[tuple[str, Boite]] = []
    lignes: list[tuple[Boite, Boite | None]] = []
    wc: list[float] = []
    for e in page.iter():
        n = _nom(e)
        if n in BLOCS and (b := _boite(e)) is not None:
            blocs.append((n, b))
            if n == "TextBlock":
                for ligne in e:
                    if _nom(ligne) == "TextLine" and (bl := _boite(ligne)):
                        lignes.append((bl, b))
        elif n == "String" and e.get("WC"):
            try:
                wc.append(float(e.get("WC", "")))
            except ValueError:
                pass
    return {
        "w": float(page.get("WIDTH") or 0),
        "h": float(page.get("HEIGHT") or 0),
        "classe": page.get("PAGECLASS") or "",
        "blocs": blocs,
        "lignes": lignes,
        "wc": wc,
    }


def _masque(
    boites: list[Boite], w: int, h: int, sx: float, sy: float, marge: int = 0
) -> np.ndarray:
    m = np.zeros((h, w), dtype=bool)
    for x0, y0, x1, y1 in boites:
        a, b = max(0, int(x0 * sx) - marge), max(0, int(y0 * sy) - marge)
        c, d = min(w, int(x1 * sx) + marge + 1), min(h, int(y1 * sy) + marge + 1)
        if c > a and d > b:
            m[b:d, a:c] = True
    return m


def _otsu(g: np.ndarray) -> float:
    hist = np.bincount(g.ravel(), minlength=256).astype(float)
    p = hist / hist.sum()
    omega, mu = np.cumsum(p), np.cumsum(p * np.arange(256))
    with np.errstate(divide="ignore", invalid="ignore"):
        sb = (mu[-1] * omega - mu) ** 2 / (omega * (1 - omega))
    return float(np.nanargmax(sb))


def signaux_alto(a: dict[str, object]) -> dict[str, float | int | str]:
    blocs: list[tuple[str, Boite]] = a["blocs"]  # type: ignore[assignment]
    lignes: list[tuple[Boite, Boite | None]] = a["lignes"]  # type: ignore[assignment]
    wc: list[float] = a["wc"]  # type: ignore[assignment]
    w, h = float(a["w"]), float(a["h"])  # type: ignore[arg-type]
    texte = [b for n, b in blocs if n == "TextBlock"]
    s: dict[str, float | int | str] = {
        "classe_page": str(a["classe"]),
        "n_blocs_texte": len(texte),
        "n_illustrations": sum(1 for n, _ in blocs if n != "TextBlock"),
        "n_lignes": len(lignes),
        "n_mots": len(wc),
        "wc_moyen": round(statistics.fmean(wc), 4) if wc else -1,
        "part_mots_wc_faible": round(sum(v < 0.5 for v in wc) / len(wc), 4)
        if wc
        else -1,
    }
    if w > 0 and h > 0 and blocs:
        k = 8.0  # raster au 1/8
        sw, sh = max(1, int(w / k)), max(1, int(h / k))
        boites = [b for _, b in blocs]
        union = _masque(boites, sw, sh, 1 / k, 1 / k).sum()
        somme = sum(_masque([b], sw, sh, 1 / k, 1 / k).sum() for b in boites)
        s["couverture_blocs"] = round(union / (sw * sh), 4)
        s["chevauchement_blocs"] = round((somme - union) / (sw * sh), 4)
    else:
        s["couverture_blocs"] = 0
        s["chevauchement_blocs"] = 0
    # Colonnes : deux blocs de texte côte à côte (recouvrement vertical > 50 %).
    multicol = any(
        min(a1[3], b1[3]) - max(a1[1], b1[1]) > 0.5 * min(a1[3] - a1[1], b1[3] - b1[1])
        and (a1[2] <= b1[0] or b1[2] <= a1[0])
        for i, a1 in enumerate(texte)
        for b1 in texte[i + 1 :]
    )
    s["multi_colonnes"] = int(multicol)
    s["lignes_larges_multicol"] = (
        sum(1 for b, _ in lignes if (b[2] - b[0]) > 0.6 * w) if multicol and w else 0
    )
    s["lignes_hors_bloc"] = sum(
        1
        for b, p in lignes
        if p is not None
        and not (
            p[0] - 2 <= (b[0] + b[2]) / 2 <= p[2] + 2
            and p[1] - 2 <= (b[1] + b[3]) / 2 <= p[3] + 2
        )
    )
    return s


def signaux_image(
    img_chemin: Path, a: dict[str, object], apercu: Path | None
) -> dict[str, float | int]:
    g = np.asarray(Image.open(img_chemin).convert("L"))
    h, w = g.shape
    aw, ah = float(a["w"]), float(a["h"])  # type: ignore[arg-type]
    s: dict[str, float | int] = {"img_w": w, "img_h": h}
    if aw <= 0 or ah <= 0:
        return s
    s["ecart_proportions"] = round(abs((h / w) / (ah / aw) - 1), 4)
    seuil = _otsu(g)
    encre = g < seuil
    if g.std() < 8:  # page uniforme : Otsu n'a pas de sens
        encre[:] = False
    cadre = np.zeros_like(encre)
    mx, my = int(0.03 * w), int(0.03 * h)
    cadre[my : h - my, mx : w - mx] = True
    cadre[h - 40 :, int(0.55 * w) :] = False  # mention de source incrustée
    encre &= cadre
    blocs: list[tuple[str, Boite]] = a["blocs"]  # type: ignore[assignment]
    if blocs:  # voisinage de la zone imprimée : marges du scan écartées
        x0 = min(b[0] for _, b in blocs) * w / aw - 0.10 * w
        y0 = min(b[1] for _, b in blocs) * h / ah - 0.06 * h
        x1 = max(b[2] for _, b in blocs) * w / aw + 0.10 * w
        y1 = max(b[3] for _, b in blocs) * h / ah + 0.06 * h
        zone = np.zeros_like(cadre)
        zone[max(0, int(y0)) : int(y1), max(0, int(x0)) : int(x1)] = True
        encre &= zone
    couvert = _masque([b for _, b in blocs], w, h, w / aw, h / ah, DILATATION)
    hors = encre & ~couvert
    # Bords du scan, pliures : composantes longues et minces, écartées.
    etiq, _ = ndimage.label(hors, structure=np.ones((3, 3)))
    for k, sl in enumerate(ndimage.find_objects(etiq), 1):
        hh, ww = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if (hh > 0.15 * h and ww < 0.03 * w) or (ww > 0.15 * w and hh < 0.02 * h):
            bord = etiq[sl] == k
            hors[sl][bord] = False
            encre[sl][bord] = False
    total = int(encre.sum())
    s["part_encre_page"] = round(total / cadre.sum(), 4)
    s["part_encre_hors_blocs"] = round(int(hors.sum()) / total, 4) if total else 0
    gc, gr = GRILLE
    n = 0
    for r in range(gr):
        for c in range(gc):
            sl = (
                slice(r * h // gr, (r + 1) * h // gr),
                slice(c * w // gc, (c + 1) * w // gc),
            )
            ce, ch = encre[sl].sum(), hors[sl].sum()
            if ce >= 0.03 * encre[sl].size and ch >= 0.7 * ce:
                n += 1
    s["cellules_encre_hors_blocs"] = n
    if apercu is not None:
        fond = Image.fromarray(g).convert("RGB")
        rouge = np.asarray(fond).copy()
        rouge[hors] = (220, 0, 0)
        im = Image.fromarray(rouge)
        dessin = ImageDraw.Draw(im)
        for _, (x0, y0, x1, y1) in blocs:
            dessin.rectangle(
                (x0 * w / aw, y0 * h / ah, x1 * w / aw, y1 * h / ah),
                outline=(0, 160, 0),
                width=2,
            )
        apercu.parent.mkdir(parents=True, exist_ok=True)
        im.save(apercu)
    return s


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("tirage", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("--apercus", type=int, default=40)
    a = p.parse_args()
    with a.tirage.open(encoding="utf-8") as f:
        docs = {r["ark"].rsplit("/", 1)[-1]: r for r in csv.DictReader(f)}

    pages: list[dict[str, object]] = []
    for ident, d in docs.items():
        dossier = a.dest / ident
        for chemin in sorted((dossier / "alto").glob("f*.xml")):
            vue = int(chemin.stem[1:])
            ligne: dict[str, object] = {
                "ident": ident,
                "vue": vue,
                "generation": d["generation"],
                "case_master": d["case_master"],
                "case_periode": d["case_periode"],
                "nqamoyen": d["nqamoyen"],
                "tranche_nqa": d["tranche_nqa"],
                "poids_pilote": d["poids_pilote"],
            }
            alto = lire_alto(chemin)
            ligne["alto"] = "ok" if alto else "illisible"
            if alto:
                ligne.update(signaux_alto(alto))
                img = dossier / "img" / f"f{vue:04d}.jpg"
                if img.exists():
                    ligne.update(signaux_image(img, alto, None))
            pages.append(ligne)
        manquantes = _manquantes(a.dest, ident)
        for vue in manquantes:
            pages.append(
                {
                    "ident": ident,
                    "vue": vue,
                    "generation": d["generation"],
                    "nqamoyen": d["nqamoyen"],
                    "tranche_nqa": d["tranche_nqa"],
                    "alto": "absent",
                }
            )

    # Aperçus des pages les plus suspectes.
    imagees = [x for x in pages if "part_encre_hors_blocs" in x]
    imagees.sort(
        key=lambda x: (
            -int(x["cellules_encre_hors_blocs"]),  # type: ignore[call-overload]
            -float(x["part_encre_hors_blocs"]),
        )
    )  # type: ignore[arg-type]
    for x in imagees[: a.apercus]:
        ident, vue = str(x["ident"]), int(x["vue"])  # type: ignore[call-overload]
        alto = lire_alto(a.dest / ident / "alto" / f"f{vue:04d}.xml")
        if alto:
            signaux_image(
                a.dest / ident / "img" / f"f{vue:04d}.jpg",
                alto,
                a.dest / "apercus" / f"{ident}-f{vue:04d}.png",
            )

    _ecrire_csv(a.dest / "pages.csv", pages)
    _selection(a.dest / "selection-annotation.csv", imagees)
    _rapport(a.dest / "rapport.md", docs, pages, imagees)
    print(len(pages), "pages ;", len(imagees), "avec image")


def _manquantes(dest: Path, ident: str) -> list[int]:
    import json

    vus: set[int] = set()
    journal = dest / "recolte.jsonl"
    if not journal.exists():
        return []
    for brut in journal.read_text(encoding="utf-8").splitlines():
        e = json.loads(brut)
        if e["ident"] == ident and e["nature"] == "alto" and not e["ok"]:
            vus.add(int(e["vue"]))
    present = {int(c.stem[1:]) for c in (dest / ident / "alto").glob("f*.xml")}
    return sorted(vus - present)


def _ecrire_csv(chemin: Path, lignes: list[dict[str, object]]) -> None:
    champs: list[str] = []
    for x in lignes:
        champs += [k for k in x if k not in champs]
    with chemin.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=champs)
        w.writeheader()
        w.writerows(lignes)


def _selection(chemin: Path, imagees: list[dict[str, object]], n: int = 100) -> None:
    """Les n pages les plus suspectes + n témoins tirés par MD5 parmi les autres."""
    suspectes = imagees[:n]
    reste = sorted(
        imagees[n:],
        key=lambda x: hashlib.md5(
            f"{x['ident']}/f{x['vue']}{GRAINE}".encode()
        ).hexdigest(),
    )[:n]
    lignes = [{**x, "motif": "suspecte"} for x in suspectes]
    lignes += [{**x, "motif": "temoin"} for x in reste]
    _ecrire_csv(chemin, lignes)


def _entier(v: object) -> int:
    return int(str(v))


def _med(v: list[float]) -> str:
    return f"{statistics.median(v):.3f}" if v else "—"


def _rapport(
    chemin: Path,
    docs: dict[str, dict[str, str]],
    pages: list[dict[str, object]],
    imagees: list[dict[str, object]],
) -> None:
    def tableau(cle: str) -> list[str]:
        groupes: dict[str, list[dict[str, object]]] = defaultdict(list)
        for x in pages:
            groupes[str(x.get(cle, "?"))].append(x)
        out = [
            f"| {cle} | pages | ALTO absent | sans bloc | encre hors blocs (méd.) "
            "| pages > 5 % | pages ≥ 3 cellules | mots WC < 0,5 (méd.) |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for g in sorted(groupes):
            xs = groupes[g]
            im = [x for x in xs if "part_encre_hors_blocs" in x]
            ph = [float(x["part_encre_hors_blocs"]) for x in im]  # type: ignore[arg-type]
            wcf = [
                float(x["part_mots_wc_faible"])
                for x in xs  # type: ignore[arg-type]
                if float(x.get("part_mots_wc_faible", -1)) >= 0
            ]  # type: ignore[arg-type]
            out.append(
                f"| {g} | {len(xs)} | {sum(x['alto'] != 'ok' for x in xs)} "
                f"| {sum(x.get('n_blocs_texte') == 0 for x in xs)} | {_med(ph)} "
                f"| {sum(v > 0.05 for v in ph)}/{len(ph)} "
                f"| {sum(_entier(x['cellules_encre_hors_blocs']) >= 3 for x in im)}"
                f"/{len(im)} "
                f"| {_med(wcf)} |"
            )
        return out

    nqa = [float(x["nqamoyen"]) for x in imagees]  # type: ignore[arg-type]
    ph = [float(x["part_encre_hors_blocs"]) for x in imagees]  # type: ignore[arg-type]
    rho = "—"
    if len(nqa) > 3 and len(set(nqa)) > 1:
        rang = lambda v: np.argsort(np.argsort(v))  # noqa: E731
        rho = f"{np.corrcoef(rang(nqa), rang(ph))[0, 1]:+.2f}"
    lignes = [
        "# Pilote 1 — signaux de segmentation sans vérité terrain",
        "",
        f"{len(docs)} documents, {len(pages)} pages ALTO demandées, "
        f"{len(imagees)} avec image D.",
        "",
        "Encre hors blocs : part des pixels d'encre de l'image D qu'aucun bloc "
        "ALTO ne couvre (cadre de 3 % et mention de source exclus). Cellule : case "
        f"d'une grille {GRILLE[0]}×{GRILLE[1]} encrée à ≥ 3 % dont ≥ 70 % de "
        "l'encre est hors blocs. "
        "Ce sont des signaux, pas des erreurs mesurées.",
        "",
        f"Corrélation de rang NQA × encre hors blocs (pages imagées) : {rho}.",
        "",
        "## Par génération de rangement",
        "",
        *tableau("generation"),
        "",
        "## Par tranche de NQA",
        "",
        *tableau("tranche_nqa"),
        "",
        "## Par format du master",
        "",
        *tableau("case_master"),
        "",
        "## Pages les plus suspectes",
        "",
        "| page | génération | NQA | encre hors blocs | cellules | blocs | lignes |",
        "|---|---|---|---|---|---|---|",
    ]
    for x in imagees[:30]:
        lignes.append(
            f"| {x['ident']} f{x['vue']} | {x['generation']} | {x['nqamoyen']} "
            f"| {x['part_encre_hors_blocs']} | {x['cellules_encre_hors_blocs']} "
            f"| {x.get('n_blocs_texte')} | {x.get('n_lignes')} |"
        )
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
