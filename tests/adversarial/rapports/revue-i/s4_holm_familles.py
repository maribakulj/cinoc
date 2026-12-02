"""S4 : Holm par famille déclarée (A9, B4, Q1), défauts sans déclaration."""
import math
import tempfile
from pathlib import Path

import numpy as np

from tests.adversarial.inference._inference import Doc, Hyp, monter, vue_texte

ROOT = Path(tempfile.mkdtemp(prefix="revue_i_s4_"))


def holm(ps):
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    out, run = [0.0] * m, 0.0
    for j, i in enumerate(order):
        run = max(run, min(1.0, (m - j) * ps[i]))
        out[i] = run
    return out


def prows(res):
    out, fams = [], None
    for a in res.analyses:
        d = a.payload.model_dump(mode="python")
        if d.get("kind") == "paired_inference":
            out += d["rows"]
            fams = d["families"]
    return out, fams


rng = np.random.default_rng(3)
docs = []
for i in range(12):
    n = int(rng.integers(30, 120))
    docs.append(Doc(id=f"d{i:02d}", n=n, err={
        "A": int(rng.binomial(n, 0.15)), "B": int(rng.binomial(n, 0.08)),
        "C": int(rng.binomial(n, 0.08))}))
banc = monter(ROOT / "b", docs, ["A", "B", "C"])
view = vue_texte("cer", "wer", "char_accuracy")
hyps = [
    Hyp("cer", "micro", "A", "B"),
    Hyp("cer", "macro", "A", "B"),
    Hyp("char_accuracy", "micro", "A", "B"),  # non estimable : garde sa place (p = 1)
    Hyp("wer", "micro", "B", "C", role="secondaire"),
    Hyp("cer", "micro", "B", "C", role="secondaire"),
]
res = banc.executer(view, hypotheses=hyps, analyses=None)
rows, fams = prows(res)
print("familles publiées :", [(f["role"], f["m"], f["n0_required"], len(f["members"])) for f in fams])
print("n0 attendu m=3 :", math.ceil(1 + math.log2(3 / 0.05)), "; m=2 :", math.ceil(1 + math.log2(2 / 0.05)))
for role in ("primary", "secondary"):
    fam = [r for r in rows if r["family"] == role]
    ps = [1.0 if r["p"] is None else r["p"] for r in fam]
    exp = holm(ps)
    got = [r["p_holm"] for r in fam]
    print(role, "p =", ps, "p_holm produit =", got, "Holm main (statut confirmatoire) =", [e if r["status"] == "confirmatory" else None for e, r in zip(exp, fam)])
print("statuts :", [(r["metric"], r["estimand"], r["pair"], r["status"], r["reason"]) for r in rows])
print("lignes exploratoires en mode rapide (attendu 0) :", sum(r["status"] == "exploratory" for r in rows))

# sans déclaration
res0 = banc.executer(view, hypotheses=None, analyses=None)
r0, f0 = prows(res0)
print("sans déclaration, mode rapide : lignes", len(r0), "familles", f0)
res1 = banc.executer(view, hypotheses=None, analyses="toutes")
r1, f1 = prows(res1)
print("sans déclaration, 'toutes' :", len(r1), "lignes ; statuts", sorted({r["status"] for r in r1}), "; p_holm non nulles :", sum(r["p_holm"] is not None for r in r1), "; familles", f1)
res2 = banc.executer(view, hypotheses=None, analyses=("diagnostics",))
r2, _ = prows(res2)
print("sans déclaration, ('diagnostics',) : lignes", len(r2))
# indépendance de m vis-à-vis des résultats : mêmes hypothèses, données différentes
docs2 = [Doc(id=d.id, n=d.n, err={"A": d.err["B"], "B": d.err["B"], "C": d.err["B"]}) for d in docs]
banc2 = monter(ROOT / "b2", docs2, ["A", "B", "C"])
rows2, fams2 = prows(banc2.executer(view, hypotheses=hyps, analyses=None))
print("données nulles (Δ = 0) : m identiques :", [(f["role"], f["m"]) for f in fams2] == [(f["role"], f["m"]) for f in fams],
      "; lignes :", [(r["metric"], r["estimand"], r["status"], r["p"], r["p_holm"]) for r in rows2])
