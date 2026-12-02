"""O3 (4e complement) : canonical_equal == DP lexicographique pleine (sans bande),
retracee depuis la fin : diagonale, puis suppression, puis insertion."""
import random
from cinoc.evaluation._alignment import canonical_equal
def oracle(r, h):
    n, m = len(r), len(h); K = n + m + 1
    T = [[j * K for j in range(m + 1)]]
    for i in range(1, n + 1):
        row = [i * K]
        for j in range(1, m + 1):
            row.append(min(T[i-1][j-1] + (0 if r[i-1] == h[j-1] else K - 1), T[i-1][j] + K, row[j-1] + K))
        T.append(row)
    i, j, eq = n, m, set()
    while i > 0 and j > 0:
        same = r[i-1] == h[j-1]
        if T[i][j] == T[i-1][j-1] + (0 if same else K - 1):
            if same: eq.add(j - 1)
            i, j = i - 1, j - 1
        elif T[i][j] == T[i-1][j] + K: i -= 1
        else: j -= 1
    return frozenset(eq)
rng = random.Random(1); bad = 0
for t in range(20000):
    a = rng.choice(["ab", "abc", "aab"]); n, m = rng.randint(0, 9), rng.randint(0, 9)
    r = [rng.choice(a) for _ in range(n)]; h = [rng.choice(a) for _ in range(m)]
    if canonical_equal(r, h) != oracle(r, h):
        bad += 1
        if bad < 4: print("DIFF", r, h, sorted(canonical_equal(r, h)), sorted(oracle(r, h)))
for t in range(30):  # longs et bruites
    n = rng.randint(200, 600); r = [rng.choice("abcde") for _ in range(n)]
    h = [x if rng.random() > 0.4 else rng.choice("abcde") for x in r if rng.random() > 0.1]
    if canonical_equal(r, h) != oracle(r, h): bad += 1; print("DIFF long", n)
print("ecarts", bad)
