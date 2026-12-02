"""Recalcul indépendant de la prévision (Δ micro CER, SF exact) depuis les JSON v8 bruts."""
import json, sys, itertools
from fractions import Fraction
from collections import defaultdict

path, A, B, view, metric, use_clusters = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[6] == "1"
alpha = Fraction(5, 100)
d = json.load(open(path))
clusters = {doc["id"]: doc.get("cluster") for doc in d["manifest"]["corpus"]["documents"]}
rows = defaultdict(dict)
for r in d["documents"]:
    if r["view"] != view: continue
    for s in r["scores"]:
        if s["metric"] == metric:
            rows[r["pipeline"]][r["document_id"]] = s
def en(s):
    st = s["stat"]
    if st is None: return None
    return (st["substitutions"] + st["deletions"] + st["insertions"], st["reference_length"])
docs = sorted(set(rows[A]) & set(rows[B]))
pairs = {}
for doc in docs:
    a, b = en(rows[A][doc]), en(rows[B][doc])
    if a is None or b is None: continue
    assert a[1] == b[1]
    pairs[doc] = (a[0] - b[0], a[1])
print("documents appariés", len(pairs), "sur", len(docs))
# unités
units = defaultdict(lambda: [0, 0])
for doc, (e, n) in pairs.items():
    key = ("c", clusters[doc]) if (use_clusters and clusters[doc] is not None) else ("s", doc)
    units[key][0] += e; units[key][1] += n
U = [tuple(v) for k, v in sorted(units.items(), key=lambda kv: min(doc for doc in pairs if (("c", clusters[doc]) if (use_clusters and clusters[doc]) else ("s", doc)) == kv[0]))]
E = sum(u[0] for u in U); N = sum(u[1] for u in U)
delta = Fraction(E, N)
print("unités", len(U), "Δ =", delta, float(delta))
def p_of(dlt):
    r = [e - dlt * n for e, n in U]
    T = abs(sum(r))
    k = 0; tot = 0
    for signs in itertools.product((1, -1), repeat=len(r)):
        tot += 1
        if abs(sum(s * x for s, x in zip(signs, r))) >= T: k += 1
    return Fraction(k, tot)
p0 = p_of(Fraction(0))
nz = sum(1 for e, n in U if e != 0)
print("p(0) =", p0, float(p0), "n_nonzero", nz)
# IC : balayage grossier de δ sur [-1, 1]
grid = [Fraction(i, 2000) for i in range(-4000, 4001)]
acc = [g for g in grid if p_of(g) > alpha]
print("IC (grille [-2,2]) :", float(min(acc)) if acc else None, float(max(acc)) if acc else None, "bornes de grille atteintes ?", acc and (acc[0] == grid[0], acc[-1] == grid[-1]))
