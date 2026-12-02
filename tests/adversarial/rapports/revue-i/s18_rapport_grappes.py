"""S18 : ce que le rapport écrit sous 5 grappes déclarées (famille m = 1, CER micro)."""
import re, tempfile, html as H
from pathlib import Path
import numpy as np
from cinoc.reports.renderer import default_report_renderer
from tests.adversarial.inference._inference import Doc, Hyp, monter, vue_texte
rng = np.random.default_rng(7)
docs = []
for i in range(20):
    n = int(rng.integers(20, 90))
    docs.append(Doc(id=f"d{i:02d}", n=n, err={"A": int(rng.binomial(n, .2)), "B": int(rng.binomial(n, .05)), "C": int(rng.binomial(n, .1))}, cluster=f"g{i % 5}"))
res = monter(Path(tempfile.mkdtemp()) / "b", docs, ["A", "B", "C"]).executer(vue_texte("cer"), hypotheses=[Hyp("cer", "micro", "A", "B")], analyses=None)
page = default_report_renderer().render(res, lang="fr")
text = H.unescape(re.sub(r"<[^>]+>", " ", page))
text = re.sub(r"\s+", " ", text)
for pat in (r"Famille principale[^.]*\.[^.]*\.", r"Analyse de rangs inter-moteurs[^.]*\.[^.]*\.", r"A − B, cer micro[^—]*— [a-z]+[^.]*\.", r"significati\w*", r"IC 95 %[^)]*\)"):
    for m in re.findall(pat, text)[:3]:
        print("·", m[:400])
