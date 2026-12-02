"""S21 : libellé ↔ nombre affiché à côté de l'analyse de rangs (mesures clés et
section d'inférence), sans grappe, grappes ``cluster``, grappes ``document`` ;
grappes de tailles inégales pour que les trois nombres diffèrent."""
import re, tempfile, html as H
from fractions import Fraction as F
from pathlib import Path
import numpy as np
from cinoc.reports.renderer import default_report_renderer
from tests.adversarial.inference._inference import Doc, monter, vue_texte
rng = np.random.default_rng(3)
sizes = [1, 2, 6, 3]
base, i = [], 0
for g, s in enumerate(sizes):
    for _ in range(s):
        n = int(rng.integers(20, 90))
        base.append((f"d{i:02d}", n, {p: int(rng.binomial(n, q * (1 + g))) for p, q in (("A", .05), ("B", .03), ("C", .04))}, f"g{g}"))
        i += 1
def oracle(mode):
    groups = {}
    for d, n, err, g in base:
        groups.setdefault(g, []).append((n, err))
    out = {}
    for p in "ABC":
        per_doc = [F(err[p], n) for _, n, err, _ in base]
        if mode == "cluster":
            out[p] = float(sum(sum(F(e[p], n) for n, e in grp) / len(grp) for grp in groups.values()) / len(groups))
        else:
            out[p] = float(sum(per_doc) / len(per_doc))
    return out
for mode in ("aucune", "cluster", "document"):
    docs = [Doc(id=d, n=n, err=err, cluster=None if mode == "aucune" else g) for d, n, err, g in base]
    res = monter(Path(tempfile.mkdtemp()) / mode, docs, ["A", "B", "C"]).executer(vue_texte("cer"), hypotheses=None, analyses=None, ponderation="cluster" if mode == "cluster" else "document")
    txt = re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", default_report_renderer().render(res, lang="fr"))))
    for m in re.findall(r"CER macro — .{0,200}", txt)[:1] + re.findall(r"cer macro — .{0,160}", txt)[:1]:
        print(f"[{mode}] {m}")
    print(f"[{mode}] oracle (moyenne par document = {oracle('doc')}, moyenne des grappes = {oracle('cluster')})")
    print(f"[{mode}] rangs : {[(r.test, r.n_documents, r.p) for a in res.analyses if a.payload.kind == 'rank_analyses' for r in a.payload.rows if r.test == 'friedman']}")
