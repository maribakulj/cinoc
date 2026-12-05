"""Lot B (NewsEye ATR) : la VT PAGE NewsEye d'une page, à côté de l'image et de
l'ALTO Gallica du lot A pour la même page (nom presse-<strate>-<page>). Copies."""
import shutil
import sys
import zipfile
from pathlib import Path

raw = Path(sys.argv[1])  # datasets/bnf/ocr-corrige-presse/raw/NewsEye
lot_a, out = Path(sys.argv[2]), Path(sys.argv[3])
out.mkdir(exist_ok=True)
by_page = {p.name.removesuffix(".gt.xml").split("-", 2)[2]: p.name.removesuffix(".gt.xml")
           for p in lot_a.glob("presse-*.gt.xml")}
n = 0
for archive in sorted(raw.glob("*.zip")):
    with zipfile.ZipFile(archive) as z:
        for member in z.namelist():
            page = Path(member).stem
            if not member.lower().endswith(".xml") or page not in by_page:
                continue
            name = by_page[page]
            (out / f"{name}.gt.xml").write_bytes(z.read(member))
            for f in lot_a.glob(f"{name}.*"):
                if not f.name.endswith(".gt.xml") and not (out / f.name).exists():
                    shutil.copyfile(f, out / f.name)
            n += 1
print(n, "pages dans", out)
