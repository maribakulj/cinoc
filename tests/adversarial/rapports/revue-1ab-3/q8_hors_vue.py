"""Q8 — pipeline S hors vue (seg seule) avec toutes les analyses : apparaît-il dans
une table par document du rapport (FR), dans les payloads par document, dans le CSV ?"""
import re, tempfile, collections
from pathlib import Path
from tests.adversarial.applicabilite_echecs._kit import (T, corpus, registry_with, step, pipeline, text_view, spec, execute)
from tests.adversarial.applicabilite_echecs._kit_revue import BriqueOctets, layout_octets
from cinoc.adapters.extension import AdapterStepError
from cinoc.reports.renderer import default_report_renderer
from cinoc.reports.csv_export import run_result_csv
REF = {f"d{i}": "abcdefghijklmnopqrst" for i in range(8)}
for pol in ("exclude", "empty_page"):
    with tempfile.TemporaryDirectory() as t:
        c = corpus(Path(t), REF)
        seg = BriqueOctets("seg", {d: (AdapterStepError("seg") if d == "d1" else layout_octets("")) for d in REF}, out_type=T.LAYOUT)
        ocr = BriqueOctets("ocr", {d: b"abcdefghijklmnopqrs#" for d in REF}, in_type=T.LAYOUT)
        segS = BriqueOctets("segS", {d: (AdapterStepError("x") if d in ("d0", "d2") else layout_octets("")) for d in REF}, out_type=T.LAYOUT)
        other = BriqueOctets("oth", {d: b"abcdefghijklmnopq###" for d in REF})
        s = spec(c, [pipeline("M", step("seg", "seg", out_type=T.LAYOUT), step("ocr", "ocr", in_type=T.LAYOUT)),
                     pipeline("SEGSEULE", step("seg", "segS", out_type=T.LAYOUT)), pipeline("O", step("ocr", "oth"))],
                 [text_view(metrics=("cer", "wer"))], failure_policy=pol, analyses="toutes")
        r = execute(s, registry_with(seg, ocr, segS, other))
    html = default_report_renderer().render(r, lang="fr")
    # sections contenant SEGSEULE
    secs = re.findall(r'<section[^>]*id="([^"]+)"[^>]*>(.*?)</section>', html, re.S)
    hits = [sid for sid, body in secs if "SEGSEULE" in body]
    print(pol, "sections citant le pipeline hors vue :", hits)
    for a in r.analyses:
        dump = a.payload.model_dump_json()
        if "SEGSEULE" in dump: print("   payload", a.payload.kind, a.view, dump.count("SEGSEULE"))
    csv = [l for l in run_result_csv(r).splitlines() if "SEGSEULE" in l]
    print("   CSV lignes :", collections.Counter(l.split(",")[0] for l in csv), csv[:1])
