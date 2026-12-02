"""S1 : sign_flip (énumération) contre l'oracle exact en Fraction.

Micro : e entiers, n entiers ≥ 0 (dont n = 0 : page à référence vide ; e = 0).
Macro : e = différences de scalaires rationnels k/m, n = 1.
Compte : p différente, IC différent (au-delà de 4 ulp), plusieurs morceaux,
borne ouverte.
"""
import random
import sys
from fractions import Fraction as F

import numpy as np

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else ".")
from oracle_sf import ci_exact, p_exact, signs  # noqa: E402

from cinoc.evaluation.sign_flip import sign_flip  # noqa: E402

rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 12345)


def close(x, y):
    if x is None or y is None:
        return x is None and y is None
    return abs(float(x) - y) <= 4 * np.spacing(max(abs(float(x)), 1e-300)) + 1e-15 * 0


def run(kind, cases):
    bad = {"p": [], "ci": [], "pieces": [], "open": []}
    for e, n in cases:
        S = signs(len(e))
        pe = p_exact([F(x) for x in e], [F(x) for x in n], F(0), S)
        pieces = ci_exact(e, n, S=S)
        r = sign_flip([F(x) for x in e], [F(x) for x in n], seed=0)
        if float(pe) != r.p:
            bad["p"].append((e, n, pe, r.p))
        if len(pieces) != 1:
            bad["pieces"].append((e, n, pieces))
            continue
        lo, lc, hi, hc = pieces[0]
        if (lo is not None and not lc) or (hi is not None and not hc):
            bad["open"].append((e, n, pieces[0]))
        if not (close(lo, r.ci_low) and close(hi, r.ci_high)):
            bad["ci"].append((e, n, (lo, hi), (r.ci_low, r.ci_high)))
    print(kind, len(cases), {k: len(v) for k, v in bad.items()})
    for k, v in bad.items():
        for item in v[:3]:
            print("  ", k, item)
    return bad


micro = []
for _ in range(400):
    u = rng.randint(1, 7)
    n = [rng.choice([0, 0, 1, 2, 3, 5, 8, 13]) for _ in range(u)]
    if sum(n) == 0:
        n[0] = 4
    e = [rng.randint(-6, 6) for _ in range(u)]
    # unités r_d(0) = 0 ; ex æquo
    if rng.random() < 0.3:
        e[0] = 0
    if rng.random() < 0.3 and u > 1:
        e[1], n[1] = e[0], n[0]
    if sum(n) == 0:
        n[-1] = 3
    micro.append((e, n))
run("micro", micro)

macro = []
for _ in range(400):
    u = rng.randint(1, 7)
    e = []
    for _ in range(u):
        a = F(rng.randint(0, 9), rng.choice([3, 7, 10, 11]))
        b = F(rng.randint(0, 9), rng.choice([3, 7, 10, 11]))
        e.append(a - b)
    if rng.random() < 0.3:
        e[0] = F(0)
    if rng.random() < 0.3 and u > 1:
        e[1] = -e[0]
    macro.append((e, [1] * u))
run("macro", macro)
