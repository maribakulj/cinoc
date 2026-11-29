"""N8 — vue à une seule métrique « plus haut = mieux » (char_accuracy) : la
flèche, l'ordre du tableau des moteurs et le tri du support global concordent-ils ?"""
import re, tempfile
from pathlib import Path
from tests.adversarial.applicabilite_echecs._kit import (corpus, registry_with, step, pipeline, text_view, spec, execute)
from tests.adversarial.applicabilite_echecs._kit_revue import BriqueOctets, texte_visible
from cinoc.reports.renderer import default_report_renderer
REF = {f"d{i}": "abcdefghijklmnopqrst" for i in range(6)}
with tempfile.TemporaryDirectory() as t:
    c = corpus(Path(t), REF)
    o = lambda k: {d: ("#" * k + "abcdefghijklmnopqrst"[k:]).encode() for d in REF}
    r = execute(spec(c, [pipeline(n, step("ocr", n)) for n in "ABC"], [text_view(metrics=("char_accuracy",))]),
                registry_with(BriqueOctets("A", o(6)), BriqueOctets("B", o(1)), BriqueOctets("C", o(3))))
for a in r.analyses:
    if a.payload.kind == "comparison": print("ranking", a.payload.global_support.ranking, a.payload.global_support.micro)
txt = texte_visible(default_report_renderer().render(r, lang="fr"))
m = re.search(r"Ordonné selon le tri du support global \([^)]*\)", txt); print(m.group(0) if m else "phrase absente")
