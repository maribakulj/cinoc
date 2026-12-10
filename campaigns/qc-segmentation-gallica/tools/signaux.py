"""Signaux sans vérité terrain sur l'ALTO Gallica récolté, et rapport du pilote.

    python signaux.py tirage.csv DEST [--apercus 40]

Écrit DEST/pages.csv, DEST/selection-annotation.csv, DEST/rapport.md et
DEST/apercus/*.png : blocs ALTO en vert, lignes hors blocs en rouge, lignes
couvertes seulement par une illustration en bleu. Ne juge rien : il signale. Le
seuil d'un « vrai » oubli se calibre sur les pages annotées.

Signal principal (pages avec image D) : lignes de caractères visibles sur
l'image qu'aucun bloc ALTO ne couvre. Un caractère est une petite composante
nettement plus sombre que le papier qui l'entoure (contraste local, et non un
seuil par page : papier teinté, taches et tranche du livre le trompaient).
Une ligne est une suite horizontale d'au moins 4 caractères de tailles proches.

L'image D porte, sous la page, un bandeau « Source gallica.bnf.fr » d'environ
30 px : la page occupe le haut de l'image, à la même échelle en x et en y.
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
    return lire_alto_octets(chemin.read_bytes())


def lire_alto_octets(brut: bytes) -> dict[str, object] | None:
    racine = safe_parse_xml(brut)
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


def _caracteres(g: np.ndarray) -> list[Boite]:
    """Boîtes des petites composantes plus sombres que leur voisinage."""
    f = g.astype(np.float32)
    papier = ndimage.uniform_filter(ndimage.grey_closing(g, size=(31, 31)), 15)
    papier = papier.astype(np.float32)
    encre = (papier - f) > np.maximum(25.0, 0.30 * papier)
    etiq, n = ndimage.label(encre, structure=np.ones((3, 3)))
    if n == 0:
        return []
    aires = np.bincount(etiq.ravel(), minlength=n + 1)
    out: list[Boite] = []
    for k, (sy, sx) in enumerate(ndimage.find_objects(etiq), 1):
        hh, ww = sy.stop - sy.start, sx.stop - sx.start
        if 5 <= hh <= 60 and 2 <= ww <= 90 and aires[k] >= 10:
            out.append((sx.start, sy.start, sx.stop, sy.stop))
    return out


def _lignes(cars: list[Boite]) -> list[list[Boite]]:
    """Suites horizontales de caractères voisins et de hauteurs comparables."""
    reste = sorted(cars)
    ouvertes: list[list[Boite]] = []
    for c in reste:
        hc, yc = c[3] - c[1], (c[1] + c[3]) / 2
        mieux, ecart = None, 1e9
        for li in ouvertes:
            d = li[-1]
            hd, yd = d[3] - d[1], (d[1] + d[3]) / 2
            hm = max(hc, hd)
            if (
                -0.5 * hm <= c[0] - d[2] <= 2.0 * hm
                and abs(yc - yd) <= 0.45 * hm
                and min(hc, hd) >= 0.4 * hm
                and abs(yc - yd) < ecart
            ):
                mieux, ecart = li, abs(yc - yd)
        if mieux is None:
            ouvertes.append([c])
        else:
            mieux.append(c)
    return [
        li
        for li in ouvertes
        if len(li) >= 4 and li[-1][2] - li[0][0] >= 2.5 * max(c[3] - c[1] for c in li)
    ]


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
    ech = w / aw
    hp = min(h, round(ah * ech))  # bas de la page ; le bandeau est dessous
    s["bandeau_px"] = h - round(ah * ech)
    blocs: list[tuple[str, Boite]] = a["blocs"]  # type: ignore[assignment]
    couvert = _masque([b for _, b in blocs], w, hp, ech, ech, DILATATION)
    lignes = _lignes(_caracteres(g[:hp]))

    def dehors(c: Boite) -> bool:
        return not couvert[int((c[1] + c[3]) / 2), int((c[0] + c[2]) / 2)]

    hors = [li for li in lignes if sum(map(dehors, li)) >= 0.7 * len(li)]
    # Texte couvert seulement par une illustration : il n'a pas été lu comme texte.
    texte = _masque(
        [b for n, b in blocs if n == "TextBlock"], w, hp, ech, ech, DILATATION
    )

    def sans_texte(c: Boite) -> bool:
        return not texte[int((c[1] + c[3]) / 2), int((c[0] + c[2]) / 2)]

    dans_illus = [
        li
        for li in lignes
        if li not in hors and sum(map(sans_texte, li)) >= 0.7 * len(li)
    ]
    s["n_lignes_dans_illustration"] = len(dans_illus)
    total = sum(map(len, lignes))
    s["n_lignes_vues"] = len(lignes)
    s["n_lignes_hors_blocs"] = len(hors)
    s["n_caracteres_vus"] = total
    s["part_caracteres_hors_blocs"] = (
        round(sum(map(len, hors)) / total, 4) if total else 0
    )
    if apercu is not None:
        im = Image.fromarray(g).convert("RGB")
        dessin = ImageDraw.Draw(im)
        for _, b in blocs:
            dessin.rectangle(tuple(v * ech for v in b), outline=(0, 160, 0), width=2)
        for li, teinte in [(x, (220, 0, 0)) for x in hors] + [
            (x, (0, 80, 230)) for x in dans_illus
        ]:
            dessin.rectangle(
                (
                    min(c[0] for c in li) - 2,
                    min(c[1] for c in li) - 2,
                    max(c[2] for c in li) + 2,
                    max(c[3] for c in li) + 2,
                ),
                outline=teinte,
                width=3,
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
    imagees = [x for x in pages if "part_caracteres_hors_blocs" in x]
    imagees.sort(
        key=lambda x: (
            -_sans_texte(x),  # type: ignore[call-overload]
            -float(x["part_caracteres_hors_blocs"]),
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


def _sans_texte(x: dict[str, object]) -> int:
    """Lignes vues hors de tout bloc de texte, illustration comprise."""
    return _entier(x["n_lignes_hors_blocs"]) + _entier(x["n_lignes_dans_illustration"])


def _selection(chemin: Path, imagees: list[dict[str, object]], n: int = 100) -> None:
    """Pages avec au moins une ligne sans bloc de texte (n au plus), complétées à
    2n par des témoins tirés par MD5 parmi les autres."""
    suspectes = [x for x in imagees if _sans_texte(x) > 0][:n]
    reste = sorted(
        imagees[len(suspectes) :],
        key=lambda x: hashlib.md5(
            f"{x['ident']}/f{x['vue']}{GRAINE}".encode()
        ).hexdigest(),
    )[: 2 * n - len(suspectes)]
    lignes = [{**x, "motif": "suspecte"} for x in suspectes]
    lignes += [{**x, "motif": "temoin"} for x in reste]
    _ecrire_csv(chemin, lignes)


def _entier(v: object) -> int:
    return int(str(v))


def _med(v: list[float]) -> str:
    return f"{statistics.median(v):.3f}" if v else "—"


def _moy(v: list[float]) -> str:
    return f"{statistics.fmean(v):.3f}" if v else "—"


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
            f"| {cle} | pages | ALTO absent | sans bloc | caractères hors blocs (moy.) "
            "| pages ≥ 1 ligne | pages ≥ 3 lignes | mots WC < 0,5 (méd.) |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for g in sorted(groupes):
            xs = groupes[g]
            im = [x for x in xs if "part_caracteres_hors_blocs" in x]
            ph = [float(x["part_caracteres_hors_blocs"]) for x in im]  # type: ignore[arg-type]
            wcf = [
                float(x["part_mots_wc_faible"])
                for x in xs  # type: ignore[arg-type]
                if float(x.get("part_mots_wc_faible", -1)) >= 0
            ]  # type: ignore[arg-type]
            out.append(
                f"| {g} | {len(xs)} | {sum(x['alto'] != 'ok' for x in xs)} "
                f"| {sum(x.get('n_blocs_texte') == 0 for x in xs)} | {_moy(ph)} "
                f"| {sum(_entier(x['n_lignes_hors_blocs']) >= 1 for x in im)}"
                f"/{len(im)} "
                f"| {sum(_entier(x['n_lignes_hors_blocs']) >= 3 for x in im)}"
                f"/{len(im)} "
                f"| {_med(wcf)} |"
            )
        return out

    nqa = [float(x["nqamoyen"]) for x in imagees]  # type: ignore[arg-type]
    ph = [float(x["part_caracteres_hors_blocs"]) for x in imagees]  # type: ignore[arg-type]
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
        "Ligne hors blocs : suite d'au moins 4 caractères visibles sur l'image D, "
        "dont ≥ 70 % ne sont couverts par aucun bloc ALTO. "
        "Ce sont des signaux, pas des erreurs mesurées.",
        "",
        f"Corrélation de rang NQA × caractères hors blocs (pages imagées) : {rho}.",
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
        "| page | génération | NQA | caractères hors blocs | lignes hors blocs "
        "| blocs | lignes |",
        "|---|---|---|---|---|---|---|",
    ]
    for x in imagees[:30]:
        lignes.append(
            f"| {x['ident']} f{x['vue']} | {x['generation']} | {x['nqamoyen']} "
            f"| {x['part_caracteres_hors_blocs']} | {x['n_lignes_hors_blocs']} "
            f"| {x.get('n_blocs_texte')} | {x.get('n_lignes')} |"
        )
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
