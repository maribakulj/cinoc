"""G2 — texte visible des rapports g1 : valeur écrite à côté des tests de rangs
(cross_engine, key_measures), statut exploratoire, mots interdits."""
import sys, re
from pathlib import Path
from tests.adversarial.applicabilite_echecs._kit_revue import texte_visible
for f in sys.argv[1:]:
    txt = texte_visible(Path(f).read_text())
    print("==", Path(f).name)
    for pat in (r"(CER macro|Each engine's macro CER)[^:]{0,120}:[^.]{0,40}\.\d{4}[^.]{0,60}\.\d{4}[^.]{0,60}(\.\d{4})?",
                r"(cer|mer) — (rangs|ranks)[^\n]{0,60}\(n=\d+\).{0,330}"):
        for m in re.finditer(pat, txt):
            print("  ", m.group(0)[:420])
    for pat in (r".{0,60}\bverdicts?\b.{0,60}", r".{0,60}significa\w*.{0,60}", r".{0,40}\bsignifican\w*.{0,40}", r".{0,40}moyenne par document.{0,40}"):
        for m in sorted(set(x.group(0) for x in re.finditer(pat, txt, re.I))):
            print("   [mot]", m)
