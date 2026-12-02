"""Les VT texte de BNL (gt_source: layout) sont-elles celles que l'import produirait
aujourd'hui (corpus_upload._xml_to_text, via formats.layout_text) ?"""
import glob, sys
from pathlib import Path
from cinoc.app.corpus_upload import _xml_to_text
d = Path(sys.argv[1]); diff = 0; tot = 0
for gt in sorted(d.glob("*.gt.txt")):
    xml = gt.with_name(gt.name.replace(".gt.txt", ".xml"))
    if not xml.exists(): continue
    tot += 1
    if _xml_to_text(xml) != gt.read_text(encoding="utf-8"):
        diff += 1
        if diff < 3:
            a, b = _xml_to_text(xml), gt.read_text(encoding="utf-8")
            i = next(k for k in range(min(len(a), len(b))) if a[k] != b[k]) if a[:min(len(a),len(b))] != b[:min(len(a),len(b))] else min(len(a), len(b))
            print(gt.name, len(a), len(b), repr(a[i-20:i+20]), repr(b[i-20:i+20]))
print(tot, "documents ; VT differente a la reimportation :", diff)
