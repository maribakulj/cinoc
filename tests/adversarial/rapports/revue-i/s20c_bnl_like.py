"""S20c : cas réaliste — 37 pages, deux chaînes identiques sauf sur 5 pages
(correction qui ne touche que quelques pages) : 5 différences non nulles, 32 zéros.
La loi devrait être énumérée sur 2^5 = 32 signes (p exacte immédiate)."""
from fractions import Fraction as F
from cinoc.evaluation.rank_tests import wilcoxon_test
d = [F(0)] * 37
for i, v in zip((3, 9, 17, 25, 31), (F(-2, 900), F(-1, 1000), F(3, 950), F(-4, 1100), F(-1, 700))):
    d[i] = v
print(wilcoxon_test(d, seed=0, draws=9999))
