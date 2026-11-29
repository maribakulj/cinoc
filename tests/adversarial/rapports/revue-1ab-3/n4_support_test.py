"""N4 — valeurs affichées à côté d'un test : sur le support du test, avec sa taille ?
Cas : 3 pipelines, une page à référence vide (hors D^M, dans D^μ), un échec, une
partielle. Compare n du test (payload.n_documents) au support macro global (D^M_F)
et au support micro global (D^μ_F) ; extrait la phrase du rapport FR/EN."""
import re, sys, tempfile
from pathlib import Path
from tests.adversarial.applicabilite_echecs._kit import (corpus, registry_with, step, pipeline, text_view, spec, execute)
from tests.adversarial.applicabilite_echecs._kit_revue import BriqueOctets, texte_visible
from cinoc.adapters.extension import AdapterStepError
from cinoc.reports.renderer import default_report_renderer
from cinoc.evaluation.analysis import InferencePayload
from cinoc.evaluation.comparison import ComparisonPayload
REF = {f"d{i}": "abcdefghijklmnopqrst" for i in range(8)} | {"blanc": ""}
for pol in ("exclude", "empty_page"):
    with tempfile.TemporaryDirectory() as t:
        c = corpus(Path(t), REF)
        def o(k):
            return {d: (("abcdefghijklmnopqrst"[:20 - k - (i % 3)] + "#" * (k + (i % 3))) if d != "blanc" else "zz" * (k + 1)).encode() for i, d in enumerate(REF)}
        oa = o(0); oa["d0"] = AdapterStepError("x"); oa["d1"] = b"abcdefghij"
        r = execute(spec(c, [pipeline(n, step("ocr", n)) for n in "ABC"], [text_view(metrics=("cer", "wer"))], failure_policy=pol),
                    registry_with(BriqueOctets("A", oa, partial=frozenset({"d1"})), BriqueOctets("B", o(2)), BriqueOctets("C", o(5))))
    inf = [a.payload for a in r.analyses if isinstance(a.payload, InferencePayload) and a.payload.metric == "cer"]
    comp = [a.payload for a in r.analyses if isinstance(a.payload, ComparisonPayload) and a.payload.metric == "cer"]
    g = comp[0].global_support
    print(f"== {pol}: test n={inf[0].n_documents} test={inf[0].test} | D^M_F={len(g.macro_documents)} D^μ_F={len(g.micro_documents)} micro={g.micro} macro={getattr(g,'macro',None)}")
    for lang in ("fr", "en"):
        txt = texte_visible(default_report_renderer().render(r, lang=lang))
        for m in re.finditer(r"(Test inter-moteurs \(CER\)|Inter-engine test \(CER\)).{0,420}", txt):
            print(f"  [{lang}] {m.group(0)}")
