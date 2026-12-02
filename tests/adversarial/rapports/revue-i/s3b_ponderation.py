"""S3b : macro sous grappes inégales (tailles 1, 3, 6, 10), pondérations cluster / document."""
import tempfile
from fractions import Fraction as F
from pathlib import Path
import numpy as np
from tests.adversarial.inference._inference import Doc, Hyp, monter, vue_texte
from oracle_sf import p_exact, signs, ci_exact

ROOT = Path(tempfile.mkdtemp(prefix="revue_i_s3b_"))
rng = np.random.default_rng(11)
sizes = [1, 3, 6, 10]
docs, i = [], 0
for g, s in enumerate(sizes):
    for _ in range(s):
        n = int(rng.integers(20, 90))
        docs.append(Doc(id=f"d{i:02d}", n=n, err={"A": int(rng.binomial(n, 0.2 if g == 0 else 0.1)), "B": int(rng.binomial(n, 0.08))}, cluster=f"z{3-g}"))
        i += 1
for w in ("cluster", "document"):
    banc = monter(ROOT / w, docs, ["A", "B"])
    res = banc.executer(vue_texte("cer"), hypotheses=[Hyp("cer", "macro", "A", "B")], ponderation=w)
    row = [r for a in res.analyses for r in a.payload.model_dump().get("rows", []) if a.payload.kind == "paired_inference"][0]
    groups = {}
    for d in docs:
        groups.setdefault(d.cluster, []).append(d)
    ordered = sorted(groups.values(), key=lambda g: min(d.id for d in g))
    ue, un = [], []
    for g in ordered:
        diffs = [F(d.err["A"], d.n) - F(d.err["B"], d.n) for d in g]
        ue.append(sum(diffs) / len(diffs) if w == "cluster" else sum(diffs)); un.append(F(1) if w == "cluster" else F(len(diffs)))
    print(w, "produit : Δ=", row["delta"], "p=", row["p"], "IC=", (row["ci_low"], row["ci_high"]))
    print(w, "oracle  : Δ=", float(sum(ue) / sum(un)), "p=", float(p_exact(ue, un, F(0), signs(4))), "IC=", ci_exact(ue, un))
