"""G1 — scénarios synthétiques : deux pages à référence vide (une où les moteurs
inventent, une où l'un échoue), un échec et une partielle sur des pages normales ;
CER, WER, MER, cMER ; k=2 (Wilcoxon) et k=3 (Friedman) ; grappes déclarées sous
pondération ``cluster`` ; deux politiques. Écrit les JSON et les rapports FR/EN.
Usage : python g1_scenarios.py <dossier_sortie>"""
import sys, tempfile
from pathlib import Path
from tests.adversarial.applicabilite_echecs._kit import corpus, registry_with, step, pipeline, text_view, spec, execute
from tests.adversarial.applicabilite_echecs._kit_revue import BriqueOctets
from cinoc.adapters.extension import AdapterStepError
from cinoc.domain.corpus import CorpusSpec
from cinoc.reports.renderer import default_report_renderer

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
BASE = "le chat noir dort sur le grand tapis rouge du salon"
REF = {f"p{i}": BASE for i in range(8)} | {"vide1": "", "vide2": ""}
GR = {"p0": "g1", "p1": "g1", "p2": "g1", "p3": "g1", "p4": "g2", "p5": "g3", "p6": "g3", "p7": "g3", "vide1": "g1", "vide2": "g3"}

def degrade(k, i):
    w = BASE.split()
    for j in range((k * (i + 1)) % 5):
        w[(j * 3 + k) % len(w)] = w[(j * 3 + k) % len(w)][::-1] + "x"
    return " ".join(w)

def sorties(k):
    o = {d: degrade(k, i).encode() for i, d in enumerate(REF)}
    o["vide1"] = ("bla " * (k + 1)).encode(); o["vide2"] = ("zz " * k).encode()
    return o

for k_pipes in ("AB", "ABC"):
    for pol in ("exclude", "empty_page"):
        with tempfile.TemporaryDirectory() as t:
            c = corpus(Path(t), REF)
            c = CorpusSpec(name=c.name, documents=tuple(d.model_copy(update={"cluster": GR[d.id]}) for d in c.documents), cluster_weighting="cluster")
            oa = sorties(1); oa["p0"] = AdapterStepError("x"); oa["p1"] = BASE[:20].encode(); oa["vide2"] = AdapterStepError("y")
            bricks = {"A": BriqueOctets("A", oa, partial=frozenset({"p1"})), "B": BriqueOctets("B", sorties(2)), "C": BriqueOctets("C", sorties(3))}
            r = execute(spec(c, [pipeline(n, step("ocr", n)) for n in k_pipes], [text_view(metrics=("cer", "wer", "mer", "cmer"))], failure_policy=pol, analyses="toutes"),
                        registry_with(*[bricks[n] for n in k_pipes]))
        name = f"g1_{k_pipes}_{pol}"
        (out / f"{name}.json").write_text(r.model_dump_json(indent=1))
        for lang in ("fr", "en"):
            (out / f"{name}_{lang}.html").write_text(default_report_renderer().render(r, lang=lang))
        print("écrit", name)
