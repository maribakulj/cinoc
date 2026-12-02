"""S17 : rangs sous grappes déclarées contre l'oracle (s6) : unité = grappe,
valeur = moyenne (``cluster``) ou somme (``document``) des scalaires exacts ;
tailles inégales ; et A10 en tirages avec 20 grappes."""
import tempfile
from fractions import Fraction as F
from pathlib import Path
import numpy as np
from tests.adversarial.inference._inference import Doc, monter, vue_texte
from s6_rangs_oracle import friedman_oracle, wilcoxon_oracle

ROOT = Path(tempfile.mkdtemp())
rng = np.random.default_rng(5)
sizes = [1, 3, 2, 5, 1, 4]
docs, i = [], 0
for g, s in enumerate(sizes):
    for _ in range(s):
        n = int(rng.integers(20, 80))
        docs.append(Doc(id=f"d{i:02d}", n=n, err={p: int(rng.binomial(n, q)) for p, q in (("A", .15), ("B", .1), ("C", .12))}, cluster=f"k{(7 * g) % 6}"))
        i += 1

def units(w):
    groups = {}
    for d in docs:
        groups.setdefault(d.cluster, []).append(d)
    out = []
    for g in sorted(groups.values(), key=lambda g: min(d.id for d in g)):
        row = []
        for p in "ABC":
            s = sum(F(d.err[p], d.n) for d in g)
            row.append(s / len(g) if w == "cluster" else s)
        out.append(row)
    return out

for w in ("cluster", "document"):
    res = monter(ROOT / w, docs, ["A", "B", "C"]).executer(vue_texte("cer"), hypotheses=None, analyses=None, ponderation=w)
    rows = [r for a in res.analyses if a.payload.kind == "rank_analyses" for r in a.payload.rows]
    U = units(w)
    for r in rows:
        if r.test == "wilcoxon":
            ia, ib = "ABC".index(r.pipelines[0]), "ABC".index(r.pipelines[1])
            want = float(wilcoxon_oracle([u[ia] - u[ib] for u in U]))
        else:
            want, pairs = friedman_oracle(U); want = float(want)
        print(w, r.test, r.pipelines, "n=", r.n_documents, "p produit", r.p, "oracle", want, "OK" if r.p == want else "ÉCART")

# A10 en tirages : 20 grappes de 2 documents
docs2 = []
for g in range(20):
    for j in range(2):
        n = int(rng.integers(20, 80))
        docs2.append(Doc(id=f"e{g:02d}{j}", n=n, err={"A": int(rng.binomial(n, .15)), "B": int(rng.binomial(n, .1)), "C": int(rng.binomial(n, .12))}, cluster=f"c{(g * 7) % 20}"))
def ranks(order, name):
    res = monter(ROOT / name, docs2, ["A", "B", "C"], ordre_spec=order).executer(vue_texte("cer"), hypotheses=None, analyses=None)
    return [(r.test, r.pipelines, r.n_documents, r.n_draws, r.p, tuple(p.p for p in r.pairwise)) for a in res.analyses if a.payload.kind == "rank_analyses" for r in a.payload.rows]
a, b = ranks(None, "o0"), ranks(list(rng.permutation(40)), "o1")
print("A10 rangs tirés sous grappes :", a == b, [(x[0], x[2], x[3], x[4]) for x in a])
