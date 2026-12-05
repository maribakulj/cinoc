"""metadata.csv du lot A : strate (gris, coul, nb, micro, enbnf) et grappe (le
fascicule : presse-<strate>-<fascicule>-<page> ; enbnf : le titre)."""
import csv
import sys
from pathlib import Path

folder = Path(sys.argv[1])
rows = []
for gt in sorted(folder.glob("*.gt.xml")):
    name = gt.name.removesuffix(".gt.xml")
    parts = name.split("-")
    if parts[0] == "presse":
        stratum, cluster = parts[1], f"{parts[1]}-{parts[2]}"
    else:
        stratum, cluster = "enbnf", f"enbnf-{parts[1]}"
    rows.append({"document": name, "ark": cluster, "stratum": stratum})
with open(sys.argv[2], "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["document", "ark", "stratum"])
    w.writeheader()
    w.writerows(rows)
print(len(rows), "lignes ;", len({r["ark"] for r in rows}), "grappes")
