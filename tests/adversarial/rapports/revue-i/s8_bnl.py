"""S8 : prévision BNL recalculée (JSON brut v7), par document et par grappe.

- e_d = (S+D+I)_E5 − (S+D+I)_E0, n_d = reference_length (vue « texte », cer) ;
- p(0) exacte par rencontre au milieu (2^18 × 2^19 sommes entières, exactes en
  float64), IC exact par bissection sur p(δ) (même méthode, δ réel) ;
- ce que produirait le code : sign_flip(e, n, seed=0, draws=draws_for(1)) sur
  les unités triées par id (37 > 16 : tirages) ;
- grappes : préfixe ALTO0000k du <fileName> des ALTO du corpus.
"""
import json
import re
import sys
from fractions import Fraction as F
from pathlib import Path

import numpy as np

from cinoc.evaluation.sign_flip import draws_for, sign_flip

RUN = Path(sys.argv[1])
ALTO = Path(sys.argv[2])
E5, E0 = "E5 · qwen2.5vl:3b (local)", "E0 · tesseract"
raw = json.loads(RUN.read_text())
cnt = {}
for d in raw["documents"]:
    if d["view"] != "texte" or d["pipeline"] not in (E0, E5):
        continue
    for s in d["scores"]:
        if s["metric"] == "cer":
            st = s["stat"]
            cnt.setdefault(d["document_id"], {})[d["pipeline"]] = (
                st["substitutions"] + st["deletions"] + st["insertions"], st["reference_length"])
ids = sorted(cnt)
assert len(ids) == 37
e = [cnt[i][E5][0] - cnt[i][E0][0] for i in ids]
n = [cnt[i][E0][1] for i in ids]
assert all(cnt[i][E5][1] == cnt[i][E0][1] for i in ids)


def half_sums(v):
    s = np.zeros(1)
    for x in v:
        s = np.concatenate([s + x, s - x])
    return s


def p_mitm(r):
    r = np.asarray(r, dtype=np.float64)
    T = abs(r.sum())
    a, b = half_sums(r[:18]), np.sort(half_sums(r[18:]))
    tol = 1e-9 * max(1.0, np.abs(r).sum())
    hi = len(b) - np.searchsorted(b, T - a - tol, side="left")
    lo = np.searchsorted(b, -T - a + tol, side="right")
    return float((hi + lo).sum()) / (len(a) * len(b))


ev, nv = np.array(e, float), np.array(n, float)
p0 = p_mitm(ev)
print("Δ micro E5 − E0 :", sum(e), "/", sum(n), "=", sum(e) / sum(n))
print("p(0) exacte :", p0, "= k/2^37, k =", round(p0 * 2**37))


def bound(inside, outside):
    for _ in range(80):
        mid = (inside + outside) / 2
        if p_mitm(ev - mid * nv) > 0.05:
            inside = mid
        else:
            outside = mid
    return inside, outside


dhat = sum(e) / sum(n)
lo = bound(dhat, dhat - 0.5)
hi = bound(dhat, dhat + 0.5)
print("IC exact par inversion : [", lo[0], ";", hi[0], "]  (largeur de bissection", lo[1] - lo[0], ")")
code = sign_flip(e, n, seed=0, draws=draws_for(1))
print("code (37 unités, tirages B =", code.n_draws, ", graine 0) : p =", code.p, " IC = [", code.ci_low, ";", code.ci_high, "]")

# grappes
cl = {}
for i in ids:
    m = re.search(r"<fileName>\./(ALTO\d+)-", (ALTO / f"{i}.xml").read_text())
    cl[i] = m.group(1)
groups = {}
for i in ids:
    groups.setdefault(cl[i], []).append(i)
order = sorted(groups, key=lambda g: min(groups[g]))
eg = [sum(cnt[i][E5][0] - cnt[i][E0][0] for i in groups[g]) for g in order]
ng = [sum(cnt[i][E0][1] for i in groups[g]) for g in order]
print("grappes (ordre du plus petit id) :", [(g, len(groups[g]), min(groups[g])) for g in order])
print("  e_g =", eg, " n_g =", ng)
import itertools
T = abs(sum(eg))
k = sum(1 for s in itertools.product((1, -1), repeat=5) if abs(sum(a * b for a, b in zip(s, eg))) >= T)
print("  p(0) exacte par grappe = %d/32 = %s" % (k, k / 32))
code_g = sign_flip([float(x) for x in eg], [float(x) for x in ng], seed=0)
print("  code par grappe : p =", code_g.p, " IC = [", code_g.ci_low, ";", code_g.ci_high, "]")
# macro par grappe (pondération cluster et document), mêmes 5 grappes
for w in ("cluster", "document"):
    ue, un = [], []
    for g in order:
        diffs = [F(cnt[i][E5][0], cnt[i][E0][1]) - F(cnt[i][E0][0], cnt[i][E0][1]) for i in groups[g]]
        ue.append(sum(diffs) / len(diffs) if w == "cluster" else sum(diffs))
        un.append(1 if w == "cluster" else len(diffs))
    r = sign_flip([float(x) for x in ue], [float(x) for x in un], seed=0)
    print(f"  macro par grappe ({w}) : p = {r.p}  IC = [{r.ci_low} ; {r.ci_high}]  (attendu : IC non borné, 5 unités)")
