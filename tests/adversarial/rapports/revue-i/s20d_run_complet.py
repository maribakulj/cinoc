"""S20d : un run complet, mode rapide, sans hypothèse : 30 pages, B = A sauf sur 6
pages. L'analyse de rangs (toujours calculée) énumère 2^30 signes."""
import tempfile, time
from pathlib import Path
from tests.adversarial.inference._inference import Doc, monter, vue_texte
docs = [Doc(id=f"d{i:02d}", n=60, err={"A": 5, "B": 5 if i % 5 else 2 + i % 3}) for i in range(30)]
t = time.perf_counter()
res = monter(Path(tempfile.mkdtemp()) / "b", docs, ["A", "B"]).executer(vue_texte("cer"), hypotheses=None, analyses=None)
print("terminé en", round(time.perf_counter() - t, 1), "s :", [(r.test, r.n_documents, r.n_nonzero, r.p) for a in res.analyses if a.payload.kind == "rank_analyses" for r in a.payload.rows])
