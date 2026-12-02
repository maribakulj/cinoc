"""S23 : A10 des rangs tirés avec zéros : 30 pages, B = A sur 10 pages (zéros),
20 différences non nulles (tirage) ; ordre de la spec permuté."""
import tempfile
from pathlib import Path
import numpy as np
from tests.adversarial.inference._inference import Doc, monter, vue_texte
rng = np.random.default_rng(8)
docs = []
for i in range(30):
    n = int(rng.integers(30, 90)); a = int(rng.binomial(n, .12))
    docs.append(Doc(id=f"d{i:02d}", n=n, err={"A": a, "B": a if i % 3 == 0 else int(rng.binomial(n, .09))}))
def run(order, name):
    res = monter(Path(tempfile.mkdtemp()) / name, docs, ["A", "B"], ordre_spec=order).executer(vue_texte("cer"), hypotheses=None, analyses=None)
    return [(r.n_documents, r.n_nonzero, r.n_draws, r.p) for a in res.analyses if a.payload.kind == "rank_analyses" for r in a.payload.rows]
x, y = run(None, "a"), run(list(rng.permutation(30)), "b")
print(x, y, "égales :", x == y)
