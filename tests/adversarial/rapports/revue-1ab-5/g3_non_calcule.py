"""G3 — test de rangs non calculé (support insuffisant ; aucune différence) : la moyenne
par document est-elle écrite à côté du motif (key_measures, cross_engine), FR/EN ?"""
import re, tempfile
from pathlib import Path
from tests.adversarial.applicabilite_echecs._kit import corpus, registry_with, step, pipeline, text_view, spec, execute
from tests.adversarial.applicabilite_echecs._kit_revue import BriqueOctets, texte_visible
from cinoc.reports.renderer import default_report_renderer
for cas, ref, oa, ob in (
    ("support insuffisant", {"d1": "abcdefghij", "d2": "abcdefghij"}, {"d1": b"abcdefghiX", "d2": b"abcdefghij"}, {"d1": b"abcdefgXYZ", "d2": b"abcdefghij"}),
    ("aucune différence", {f"d{i}": "abcdefghij" for i in range(6)}, {f"d{i}": b"abcdefghiX" for i in range(6)}, {f"d{i}": b"abcdefghiX" for i in range(6)}),
):
    with tempfile.TemporaryDirectory() as t:
        c = corpus(Path(t), ref)
        r = execute(spec(c, [pipeline("A", step("ocr", "A")), pipeline("B", step("ocr", "B"))], [text_view(metrics=("cer",))], analyses="toutes"),
                    registry_with(BriqueOctets("A", oa), BriqueOctets("B", ob)))
    inf = next(a.payload for a in r.analyses if a.payload.kind == "inference")
    print("==", cas, "| not_computed:", inf.not_computed, "| n:", inf.n_documents)
    for lang in ("fr", "en"):
        txt = texte_visible(default_report_renderer().render(r, lang=lang))
        for pat in (r"(CER macro|Each engine's macro CER)[^.]{0,160}\d[.,]\d{4}[^.]{0,40}\d[.,]\d{4}", r"cer — (rangs|ranks).{0,300}"):
            m = re.search(pat, txt)
            print(f"  [{lang}]", m.group(0)[:330] if m else "(absent)")
