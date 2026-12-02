"""S7 : « aucun rejet possible » lu sur n_informative, alors que des unités à
référence vide (n_d = 0, e_d ≠ 0) entrent dans la loi de SF du Δ micro.

5 documents à référence non vide (A pire partout) + 1 page à référence vide où
A invente 4 caractères de plus que B. m = 1 → n₀ requis = 6. Unités SF = 6, toutes
à r_d(0) ≠ 0 → p = 2/64 = 0,03125 (énumération à la main), p_holm = 0,03125 < α.
"""
import itertools
import re
import tempfile
from pathlib import Path

from cinoc.reports.renderer import default_report_renderer
from tests.adversarial.inference._inference import Doc, Hyp, monter, vue_texte

ROOT = Path(tempfile.mkdtemp(prefix="revue_i_s7_"))
docs = [Doc(id=f"d{i:02d}", n=40, err={"A": 6 + i, "B": 1}) for i in range(5)]
docs.append(Doc(id="d05", n=0, err={"A": 4, "B": 0}))
banc = monter(ROOT / "b", docs, ["A", "B"])
res = banc.executer(vue_texte("cer"), hypotheses=[Hyp("cer", "micro", "A", "B")], analyses=None)
row = [r for a in res.analyses if a.payload.kind == "paired_inference" for r in a.payload.rows][0]
print("ligne :", row.status, "p=", row.p, "p_holm=", row.p_holm, "n_units=", row.n_units, "n_nonzero=", row.n_nonzero, "IC=", (row.ci_low, row.ci_high))

e = [5 + i for i in range(5)] + [4]
T = sum(e)
k = sum(1 for s in itertools.product((1, -1), repeat=6) if abs(sum(a * b for a, b in zip(s, e))) >= T)
print("énumération à la main : p =", k / 64)

html = default_report_renderer().render(res, lang="fr")
m = re.search(r"Famille principale[^<]*", html)
print("rapport :", m.group(0) if m else "(phrase absente)")
