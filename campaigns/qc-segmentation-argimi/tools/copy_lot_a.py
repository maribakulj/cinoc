"""Lot A (presse BnF « bloc ») rangé pour `cinoc corpus qc` : copies de
bnf-presse-geo-cinoc/corpus-v2 (montage rclone : pas de liens). <nom>.<image>, <nom>.xml (ALTO Gallica),
<nom>.gt.xml (VT PAGE)."""
import shutil
import sys
from pathlib import Path

src = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2])
out.mkdir(exist_ok=True)
n = 0
for alto in sorted(src.glob("*.gallica.alto.xml")):
    name = alto.name.removesuffix(".gallica.alto.xml")
    gt = src / f"{name}.gt.xml"
    images = [p for p in src.glob(f"{name}.*") if p.suffix.lower() in {".tif", ".tiff", ".jpg", ".jp2", ".png"}]
    if not gt.exists() or not images:
        continue
    for target, link in ((images[0], out / f"{name}{images[0].suffix}"), (alto, out / f"{name}.xml"), (gt, out / f"{name}.gt.xml")):
        if not link.exists():
            shutil.copyfile(target, link)
    n += 1
print(f"{n} pages copiées dans {out}")
