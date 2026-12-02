"""S2 : niveau de SF sous H0 (A et B échangeables par unité), Clopper-Pearson 95 %.

Données : r_u = s_u · |x_u|, s_u signes indépendants équiprobables (H0 exacte) ;
x_u entiers (micro, n_u > 0 variés, n_u = 0 pour quelques unités) ou flottants
(macro).  Seuils : α = 0,05, α/m (m = 10 et 50 : Holm).  Niveau attendu ≤ seuil.
Contrôle aussi la cohérence p ↔ IC : 0 ∈ IC ⇔ p > α.
"""
import sys

import numpy as np
from scipy.stats import beta

from cinoc.evaluation.sign_flip import draws_for, sign_flip


def cp_upper(k, n, conf=0.95):
    return 1.0 if k == n else float(beta.ppf(1 - (1 - conf) / 2, k + 1, n - k))


def sim(label, units, reps, macro, draws, seed_data):
    rng = np.random.default_rng(seed_data)
    ps, incoh = [], 0
    for _ in range(reps):
        if macro:
            x = rng.normal(0, 0.1, units)
            n = np.ones(units)
        else:
            n = rng.integers(0, 400, units).astype(float)
            n[: max(1, units // 8)] = 0.0  # pages à référence vide
            x = rng.integers(0, 40, units).astype(float)
            if n.sum() == 0:
                n[-1] = 10
        s = rng.choice([-1.0, 1.0], units)
        e = s * x
        r = sign_flip(e.tolist(), n.tolist(), seed=0, draws=draws)
        ps.append(r.p)
        inside = (r.ci_low is None or r.ci_low <= 0) and (r.ci_high is None or r.ci_high >= 0)
        if inside != (r.p > 0.05):
            incoh += 1
    ps = np.array(ps)
    for t in (0.05, 0.005, 0.001):
        k = int((ps <= t).sum())
        print(f"{label:28s} t={t:<6} rejets={k:5d}/{reps}  taux={k/reps:.4f}  CP95 sup={cp_upper(k, reps):.4f}  {'OK' if k/reps <= t or cp_upper(k,reps) >= t else 'DÉPASSE'}")
    print(f"{label:28s} incohérences p/IC : {incoh}")


reps = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
sim("micro énum n=10", 10, reps, False, 9999, 1)
sim("macro énum n=10", 10, reps, True, 9999, 2)
sim("micro tirés n=24 B=9999", 24, reps, False, draws_for(10), 3)
sim("macro tirés n=24 B=9999", 24, reps, True, draws_for(10), 4)
