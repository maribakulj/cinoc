"""B1 — variantes : valeur à côté d'un test de rangs = macro du test, sur son support ?
(1) grappes déclarées, pondération ``cluster`` (taille inégale) ; (2) métrique MER
(scalaire défini sur une page à référence vide : hors D^M mais dans le test) ;
(3) sous les deux politiques, avec un échec et une partielle ; tableau détaillé
cross_engine (analyses « toutes ») et phrase key_measures.
Référence indépendante : moyenne en Fraction des valeurs par document des lignes
réellement testées (l'Omnibus recalculé par le script), par document et par grappe."""
import re, tempfile
from fractions import Fraction
from pathlib import Path
from tests.adversarial.applicabilite_echecs._kit import (corpus, registry_with, step, pipeline, text_view, spec, execute)
from tests.adversarial.applicabilite_echecs._kit_revue import BriqueOctets, texte_visible
from cinoc.adapters.extension import AdapterStepError
from cinoc.reports.renderer import default_report_renderer
from cinoc.evaluation.analysis import InferencePayload
from cinoc.evaluation.comparison import ComparisonPayload
from cinoc.domain.corpus import CorpusSpec

REF = {f"d{i}": "abcdefghijklmnopqrst" for i in range(9)} | {"blanc": ""}
GRAPPE = {"d0": "g1", "d1": "g1", "d2": "g1", "d3": "g1", "d4": "g1", "d5": "g1", "d6": "g2", "d7": "g3", "d8": "g3", "blanc": "g3"}

def sorties(k):
    out = {}
    for i, d in enumerate(REF):
        if d == "blanc":
            out[d] = b"zz" * (k + 1)
        else:
            e = (k * (i + 1)) % 9
            out[d] = ("abcdefghijklmnopqrst"[: 20 - e] + "#" * e).encode()
    return out

for pol in ("exclude", "empty_page"):
    with tempfile.TemporaryDirectory() as t:
        c = corpus(Path(t), REF)
        c = CorpusSpec(name=c.name, documents=tuple(d.model_copy(update={"cluster": GRAPPE[d.id]}) for d in c.documents), cluster_weighting="document")
        oa = sorties(1); oa["d0"] = AdapterStepError("x"); oa["d1"] = b"abcdefghij"
        r = execute(spec(c, [pipeline(n, step("ocr", n)) for n in "ABC"], [text_view(metrics=("cer", "mer"))], failure_policy=pol, analyses="toutes"),
                    registry_with(BriqueOctets("A", oa, partial=frozenset({"d1"})), BriqueOctets("B", sorties(2)), BriqueOctets("C", sorties(4))))
    html = {lang: texte_visible(default_report_renderer().render(r, lang=lang)) for lang in ("fr", "en")}
    for metric in ("cer", "mer"):
        inf = next(a.payload for a in r.analyses if isinstance(a.payload, InferencePayload) and a.payload.metric == metric)
        g = next(a.payload for a in r.analyses if isinstance(a.payload, ComparisonPayload) and a.payload.metric == metric).global_support
        # lignes testées : documents où les trois valeurs principales existent
        vals = {}
        for d in r.documents:
            s = next(s for s in d.scores if s.metric == metric)
            vals.setdefault(d.document_id, {})[d.pipeline] = s.value
        testes = [doc for doc in sorted(vals) if all(vals[doc].get(p) is not None for p in "ABC")]
        par_doc = {p: float(sum(Fraction(vals[d][p]) for d in testes) / len(testes)) for p in "ABC"}
        gr = {}
        for d in testes: gr.setdefault(GRAPPE[d], []).append(d)
        par_grappe = {p: float(sum(sum(Fraction(vals[d][p]) for d in ds) / len(ds) for ds in gr.values()) / len(gr)) for p in "ABC"}
        print(f"== {pol} {metric}: test n={inf.n_documents} lignes testées={len(testes)} ({'blanc' in testes and 'avec' or 'sans'} blanc) | D^M_F={len(g.macro_documents)}")
        print(f"   publié global_support.macro = { {k: round(v,4) for k,v in g.macro.items()} }")
        print(f"   attendu moyenne par document des lignes testées = { {k: round(v,4) for k,v in par_doc.items()} }")
        print(f"   attendu moyenne par grappe des lignes testées   = { {k: round(v,4) for k,v in par_grappe.items()} }")
        for lang in ("fr", "en"):
            m = re.search(rf"{metric} — (rangs|ranks).{{0,40}}\(n=\d+\).{{0,260}}", html[lang])
            print(f"   [{lang} cross_engine] {m.group(0) if m else '(absent)'}")
    for lang in ("fr", "en"):
        m = re.search(r"(CER macro de chaque moteur|Each engine's macro CER)[^.]*\.\d*[^.]*\.?\d*[^.]*", html[lang])
        print(f"   [{lang} key_measures] {m.group(0) if m else '(absent)'}")
