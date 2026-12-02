"""P20 : compute_ner (ner_f1) contre l'enumeration (criteres 1-3 sur empans 1-D,
labels casefold, seuil inclusif 2|inter| >= |union|, forme lue aux offsets).
Texte identique des deux cotes (R14 = identite)."""
import random, sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from oracle_match import oracle, criteria
from cinoc.evaluation.matching import Candidate
from cinoc.evaluation.ner import Entity, EntitySet, compute_ner
rng = random.Random(9); bad = 0
for t in range(4000):
    text = "".join(rng.choice("ab ") for _ in range(12))
    def ent():
        s = rng.randint(0, 10); e = rng.randint(s, 12)
        return Entity(label=rng.choice(["PER", "per", "LOC"]), start=s, end=e)
    R = tuple(ent() for _ in range(rng.randint(0, 4))); H = tuple(ent() for _ in range(rng.randint(0, 4)))
    c = compute_ner(EntitySet(text, R), EntitySet(text, H))
    refs = [Candidate((e.start, 0, e.end, 1), text[e.start:e.end], e.label.casefold()) for e in R]
    hyps = [Candidate((e.start, 0, e.end, 1), text[e.start:e.end], e.label.casefold()) for e in H]
    (k, iou, negd), _ = oracle(refs, hyps)[0]
    if c.tp != k or c.fp != len(H) - k or c.fn != len(R) - k:
        bad += 1; print("TP", R, H, c.tp, k)
# seuil inclusif exact : ref [0,4) ; hyp [0,2) (IoU 1/2 exactement) apparie ; [0,1) non ; largeur enorme
for n, (hs, he), want in ((4, (0, 2), 1), (4, (0, 1), 0), (2000, (0, 1000), 1), (2000, (0, 999), 0), (3, (1, 3), 1), (3, (0, 2), 1), (3, (0, 1), 0)):
    c = compute_ner(EntitySet("x" * n, (Entity("PER", 0, n),)), EntitySet("x" * n, (Entity("PER", hs, he),)))
    if c.tp != want: bad += 1; print("SEUIL", n, hs, he, c.tp, want)
print("mismatches", bad)
