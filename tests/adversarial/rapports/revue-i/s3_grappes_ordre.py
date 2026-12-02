"""S3 : grappes (A8), ordre (A10), tirages bit à bit, rangs sous grappes.

Monte de vrais runs (evaluate_run) avec l'outillage d'entrée des tests ; vérifie
les sorties contre un calcul indépendant (numpy pur, Fraction).
"""
import sys
import tempfile
from fractions import Fraction as F
from pathlib import Path

import numpy as np

from tests.adversarial.inference._inference import Doc, Hyp, monter, vue_texte

ROOT = Path(tempfile.mkdtemp(prefix="revue_i_s3_"))


def rows(result, kind):
    out = []
    for a in result.analyses:
        d = a.payload.model_dump(mode="python")
        if d.get("kind") == kind:
            out += d["rows"]
    return out


def run(docs, name, order=None, hyps=None, weighting="cluster", analyses="toutes"):
    banc = monter(ROOT / name, docs, ["A", "B"], ordre_spec=order)
    return banc.executer(
        vue_texte("cer"),
        hypotheses=hyps or [Hyp("cer", "micro", "A", "B"), Hyp("cer", "macro", "A", "B")],
        ponderation=weighting,
        analyses=analyses,
    )


def key(r):
    return (r["estimand"], r["p"], r["ci_low"], r["ci_high"], r["n_draws"], r["n_units"])


def own_drawn_p(e, n, seed, B):
    rng = np.random.Generator(np.random.PCG64(seed))
    s = 1 - 2 * rng.integers(0, 2, size=(B, len(e)))
    T = abs(sum(e))
    k = int(np.sum(np.abs(s @ np.asarray(e, dtype=np.int64)) >= T))
    return (k + 1) / (B + 1)


rng = np.random.default_rng(7)
# 20 documents (> 16 : tirages), ids volontairement non triés dans la spec
docs = []
for i in range(20):
    n = int(rng.integers(20, 90))
    docs.append(Doc(id=f"d{i:02d}", n=n, err={"A": int(rng.binomial(n, 0.12)), "B": int(rng.binomial(n, 0.08))}))

# --- A10 : ordre de la spec ---------------------------------------------
base = run(docs, "ordre0")
perm = list(rng.permutation(20))
other = run(docs, "ordre1", order=perm)
b0 = sorted(key(r) for r in rows(base, "paired_inference"))
b1 = sorted(key(r) for r in rows(other, "paired_inference"))
print("A10 ordre : identiques bit à bit :", b0 == b1)
for r in rows(base, "paired_inference"):
    print("   ", r["estimand"], r["status"], "p=", r["p"], "IC=", (r["ci_low"], r["ci_high"]), "B=", r["n_draws"], "seed=", r["seed"])

# --- tirages : p recalculée à la main (unités triées par id) -----------
srt = sorted(docs, key=lambda d: d.id)
e = [d.err["A"] - d.err["B"] for d in srt]
n = [d.n for d in srt]
micro = [r for r in rows(base, "paired_inference") if r["estimand"] == "micro"][0]
mine = own_drawn_p(e, n, 0, 9999)
print("tirages : p produit =", micro["p"], "; p recalculée (PCG64(0), size=(B,n), tri par id) =", mine, "; égales :", micro["p"] == mine)

# --- A8 : singletons déclarés = par document ------------------------------
single = [Doc(id=d.id, n=d.n, err=d.err, cluster=f"g-{d.id}") for d in docs]
rs = run(single, "single")
s0 = sorted(key(r)[1:] for r in rows(base, "paired_inference"))
s1 = sorted(key(r)[1:] for r in rows(rs, "paired_inference"))
print("A8 singletons = documents (p, IC, B, n) :", s0 == s1, "; unité publiée :", {r["unit"] for r in rows(rs, "paired_inference")})

# --- A8 : deux groupements → deux résultats ------------------------------
g1 = [Doc(id=d.id, n=d.n, err=d.err, cluster=f"g{i % 5}") for i, d in enumerate(docs)]
g2 = [Doc(id=d.id, n=d.n, err=d.err, cluster=f"h{i // 4}") for i, d in enumerate(docs)]
r1, r2 = run(g1, "g1"), run(g2, "g2")
k1 = sorted(key(r) for r in rows(r1, "paired_inference"))
k2 = sorted(key(r) for r in rows(r2, "paired_inference"))
print("A8 deux groupements différents :", k1 != k2)
for r in rows(r1, "paired_inference"):
    print("   g1", r["estimand"], "p=", r["p"], "IC=", (r["ci_low"], r["ci_high"]), "n_units=", r["n_units"], "n_nonzero=", r["n_nonzero"])

# --- macro sous grappes : pondération cluster / document, oracle exact ---
def own_macro(groups, weighting):
    from oracle_sf import p_exact, signs
    units_e, units_n = [], []
    for g in groups:
        diffs = [F(d.err["A"], d.n) - F(d.err["B"], d.n) for d in g]
        if weighting == "cluster":
            units_e.append(sum(diffs) / len(diffs)); units_n.append(F(1))
        else:
            units_e.append(sum(diffs)); units_n.append(F(len(diffs)))
    return float(p_exact(units_e, units_n, F(0), signs(len(groups)))), float(sum(units_e) / sum(units_n))

groups = {}
for d in g1:
    groups.setdefault(d.cluster, []).append(d)
ordered = sorted(groups.values(), key=lambda g: min(d.id for d in g))
for w in ("cluster", "document"):
    res = run(g1, f"w-{w}", weighting=w)
    m = [r for r in rows(res, "paired_inference") if r["estimand"] == "macro"][0]
    po, do = own_macro(ordered, w)
    print(f"macro pondération {w}: produit p={m['p']} Δ={m['delta']} ; oracle p={po} Δ={do}")

# --- rangs sous grappes déclarées ---------------------------------------
rk = rows(r1, "rank_analyses")
print("rangs sous 5 grappes déclarées :", [(r["test"], r["n_documents"], r["p"]) for r in rk])
print("   attendu (§ 2.1 d, Grappes) : rangs sur les moyennes par grappe (n = 5) ou non publiés")
