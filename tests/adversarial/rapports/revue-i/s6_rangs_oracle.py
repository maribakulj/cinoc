"""S6 : Wilcoxon, Friedman, Nemenyi contre une énumération à la main (Fraction)."""
import itertools
import random
from fractions import Fraction as F

from cinoc.evaluation.rank_tests import friedman_test, wilcoxon_test


def midranks(vals):
    s = sorted(vals)
    out = []
    for v in vals:
        lo = s.index(v)
        hi = len(s) - 1 - s[::-1].index(v)
        out.append(F(lo + hi + 2, 2))
    return out


def wilcoxon_oracle(d):
    nz = [x for x in d if x != 0]
    if not nz:
        return None
    r = midranks([abs(x) for x in nz])
    mu = sum(r) / 2
    t = sum(ri for ri, x in zip(r, nz) if x > 0)
    cnt = tot = 0
    for s in itertools.product((0, 1), repeat=len(nz)):
        tt = sum(ri for ri, si in zip(r, s) if si)
        cnt += abs(tt - mu) >= abs(t - mu)
        tot += 1
    return F(cnt, tot)


def friedman_oracle(rows):
    k = len(rows[0])
    ranks = [midranks(list(row)) for row in rows]
    obs = [sum(r[j] for r in ranks) for j in range(k)]
    crit = sum(x * x for x in obs)
    perms = [list(itertools.permutations(r)) for r in ranks]
    c = 0
    pair_counts = {pq: 0 for pq in itertools.combinations(range(k), 2)}
    tot = 0
    for combo in itertools.product(*perms):
        R = [sum(row[j] for row in combo) for j in range(k)]
        c += sum(x * x for x in R) >= crit
        spread = max(R) - min(R)
        for a, b in pair_counts:
            pair_counts[(a, b)] += spread >= abs(obs[a] - obs[b])
        tot += 1
    return F(c, tot), tuple(F(v, tot) for v in pair_counts.values())


rng = random.Random(5)
bad_w = 0
for _ in range(300):
    n = rng.randint(1, 12)
    d = [F(rng.randint(-4, 4), rng.choice([1, 2, 3, 10])) for _ in range(n)]
    got = wilcoxon_test(d, seed=0, draws=9999)
    want = wilcoxon_oracle(d)
    if want is None:
        ok = got.p is None and got.reason == "no_difference"
    else:
        ok = got.p == float(want)
    if not ok:
        bad_w += 1
        if bad_w <= 3:
            print("Wilcoxon diffère :", d, got, float(want) if want is not None else None)
print("Wilcoxon : écarts", bad_w, "/ 300")

bad_f = 0
for _ in range(120):
    k = 3
    n = rng.randint(1, 5)
    rows = [[F(rng.randint(0, 3), 4) for _ in range(k)] for _ in range(n)]
    got = friedman_test(rows, seed=0, draws=9999)
    if all(len(set(r)) == 1 for r in rows):
        ok = got.p is None
    else:
        p, pairs = friedman_oracle(rows)
        ok = got.p == float(p) and got.pairwise == tuple(float(x) for x in pairs) and got.n_draws is None
    if not ok:
        bad_f += 1
        if bad_f <= 3:
            print("Friedman diffère :", rows, got, friedman_oracle(rows))
print("Friedman/Nemenyi (k=3, n ≤ 5, énumération) : écarts", bad_f, "/ 120")

# k = 4, n = 3 : (4!)^3 = 13824 ≤ 2^16, énuméré
rows = [[F(1), F(2), F(2), F(5)], [F(3), F(1), F(0), F(0)], [F(2), F(2), F(9), F(1)]]
got = friedman_test(rows, seed=0, draws=9999)
p, pairs = friedman_oracle(rows)
print("Friedman k=4 n=3 :", got.p, float(p), got.pairwise == tuple(float(x) for x in pairs))
