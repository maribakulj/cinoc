"""Seuil inclusif exact entre pages de dimensions differentes et enormes (P17, O2)."""
from fractions import Fraction as F
from cinoc.domain.layout import LayoutPage, CanonicalLayout
from tests.adversarial.correspondance._correspondance import region, observer
cases = []
for W1, W2 in ((100, 200), (10**18 + 1, 2 * (10**18 + 1)), (999983, 1999966), (7, 14)):
    H = 10
    for x1 in (W1 // 2, W1 // 2 - 1, W1 // 2 + 1):
        ref = CanonicalLayout(pages=(LayoutPage(width=W1, height=H, regions=(region("r", (0, 0, x1, H), "t"),)),))
        hyp = CanonicalLayout(pages=(LayoutPage(width=W2, height=H, regions=(region("h", (0, 0, x1, H), "t"),)),))
        rr, rh = F(x1, W1), F(x1, W2)
        iou = min(rr, rh) / max(rr, rh)
        want = int(iou >= F(1, 2))
        got = observer("region_detection", ref, hyp).stat.tp
        cases.append((W1, W2, x1, got == want))
print("ok" if all(c[3] for c in cases) else [c for c in cases if not c[3]])
