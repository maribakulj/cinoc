"""S12 : A10 pour les rangs en tirages — permuter l'ordre des documents de la
spec (mêmes ids, mêmes sorties) change-t-il la p de Wilcoxon / Friedman tirée ?"""
import tempfile
from pathlib import Path
import numpy as np
from tests.adversarial.inference._inference import Doc, monter, vue_texte
ROOT = Path(tempfile.mkdtemp())
rng = np.random.default_rng(21)
docs = []
for i in range(24):
    n = int(rng.integers(30, 120))
    docs.append(Doc(id=f"d{i:02d}", n=n, err={"A": int(rng.binomial(n, .12)), "B": int(rng.binomial(n, .09)), "C": int(rng.binomial(n, .10))}))
def ranks(order, name):
    banc = monter(ROOT / name, docs, ["A", "B", "C"], ordre_spec=order)
    res = banc.executer(vue_texte("cer"), hypotheses=None, analyses=None)
    return [(r.test, r.pipelines, r.n_nonzero, r.n_draws, r.p, tuple(p.p for p in r.pairwise)) for a in res.analyses if a.payload.kind == "rank_analyses" for r in a.payload.rows]
a = ranks(None, "o0")
b = ranks(list(rng.permutation(24)), "o1")
for x, y in zip(a, b):
    print(x[0], x[1], "non nulles", x[2], "B", x[3], "| p ordre id :", x[4], "| p ordre permuté :", y[4], "| égales :", x[4] == y[4] and x[5] == y[5])
