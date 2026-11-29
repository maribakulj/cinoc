"""N6 sous les deux politiques, deux pipelines : un document sans grappe dont l'id
égale une grappe déclarée ; un échec dans la grappe déclarée (noté vide sous
empty_page). Macro publié des deux qualités et des supports comparison contre un
oracle qui regroupe (declared, g) ≠ (singleton, g). Inférence : nombre d'unités."""
import json, tempfile, sys
from fractions import Fraction
from pathlib import Path
from cinoc.domain.corpus import CorpusSpec
from cinoc.adapters.extension import AdapterStepError
from tests.adversarial.applicabilite_echecs._kit import (corpus, registry_with, step, pipeline, text_view, spec, execute)
from tests.adversarial.applicabilite_echecs._kit_revue import BriqueOctets
from tests.adversarial._contrat import document_en_grappe, corpus_declare
sys.path.insert(0, __file__.rsplit("/", 1)[0])
REF = {"g": "abcdefghij", "x1": "abcdefghij", "x2": "abcdefghij", "x3": "abcdefghij"}
GR = {"x1": "g", "x2": "g", "x3": "h"}
def cer(s): return Fraction(s["substitutions"] + s["deletions"] + s["insertions"], s["reference_length"])
for pol in ("exclude", "empty_page"):
    with tempfile.TemporaryDirectory() as t:
        base = corpus(Path(t), REF)
        docs = tuple(document_en_grappe(d, GR[d.id]) if d.id in GR else d for d in base.documents)
        cs = corpus_declare(CorpusSpec(name="ce", documents=docs), target_population="p", cluster_weighting="cluster")
        oa = {"g": b"##########", "x1": AdapterStepError("x"), "x2": b"abcdefghij", "x3": b"abcde#####"}
        ob = {"g": b"a#########", "x1": b"abcdefghi#", "x2": b"abcdefghij", "x3": b"abcdefghij"}
        r = execute(spec(cs, [pipeline("A", step("ocr", "a")), pipeline("B", step("ocr", "b"))], [text_view()], failure_policy=pol),
                    registry_with(BriqueOctets("a", oa), BriqueOctets("b", ob)))
    d = json.loads(r.model_dump_json())
    key = {x["document_id"]: (("declared", x["cluster"]) if x["cluster"] is not None else ("singleton", x["document_id"])) for x in d["documents"]}
    for p in d["pipelines"]:
        for qual in ("conditional_aggregate", "operational_aggregate"):
            s0 = p[qual][0]
            groups = {}
            for x in d["documents"]:
                if x["pipeline"] != p["pipeline"]: continue
                sc = x["scores"][0]
                st = sc["stat"] if qual == "conditional_aggregate" else (sc["stat"] or sc.get("stat_partielle") or sc.get("stat_vide"))
                if qual == "conditional_aggregate" and not (sc["availability"] == "available" and sc["validity"] == "valid"): st = None
                if st is None or st["reference_length"] == 0: continue
                groups.setdefault(key[x["document_id"]], []).append(cer(st))
            oracle = sum((sum(v) / len(v) for v in groups.values()), Fraction(0)) / len(groups) if groups else None
            print(f"{pol} {p['pipeline']} {qual[:4]} macro={s0['macro']} oracle={float(oracle) if oracle is not None else None} groupes={sorted(groups)}")
    for a in d["analyses"]:
        pl = a["payload"]
        if pl["kind"] == "comparison":
            print(f"  comparison pairs macro={[ (q['a'],q['b'],q.get('macro')) for q in pl['pairs']]} global macro={pl['global_support'].get('macro')}")
        if pl["kind"] == "inference":
            print(f"  inference test={pl.get('test')} n={pl.get('n_documents')} not_computed={pl.get('not_computed')}")
