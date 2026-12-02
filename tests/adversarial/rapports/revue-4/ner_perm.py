"""NER : compute_ner invariant par permutation des entites des deux cotes (rang 0
pour tous : cles egales possibles entre labels differents)."""
import random
from collections import Counter
from cinoc.evaluation.ner import Entity, EntitySet, compute_ner
def sig(c):
    return (c.tp, c.fp, c.fn, c.tp_exact, dict(c.cat_tp), dict(c.cat_fp), dict(c.cat_fn),
            Counter((e.label.casefold(), e.start, e.end) for e in c.missed), Counter((e.label.casefold(), e.start, e.end) for e in c.hallucinated))
rng = random.Random(3); bad = 0
for t in range(5000):
    ref_text = "".join(rng.choice("ab") for _ in range(8)); hyp_text = ref_text
    def ent():
        s = rng.randint(0, 6); return Entity(label=rng.choice(["PER", "LOC", "per"]), start=s, end=rng.randint(s + 1, 8))
    R = [ent() for _ in range(rng.randint(0, 4))]; H = [ent() for _ in range(rng.randint(0, 4))]
    base = sig(compute_ner(EntitySet(ref_text, tuple(R)), EntitySet(hyp_text, tuple(H))))
    for _ in range(3):
        r2, h2 = R[:], H[:]; rng.shuffle(r2); rng.shuffle(h2)
        if sig(compute_ner(EntitySet(ref_text, tuple(r2)), EntitySet(hyp_text, tuple(h2)))) != base:
            bad += 1
            if bad < 3: print("DIFF", R, H)
            break
print("violations", bad)
