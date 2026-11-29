"""V1 — mots de verdict dans le texte visible des rapports (FR/EN) et de /history."""
import sys, re
from pathlib import Path
from tests.adversarial.applicabilite_echecs._kit_revue import texte_visible
pats = [r"\bsignificati\w*", r"\bsignificant\w*", r"\bverdicts?\b", r"\bconfirmato\w*"]
for f in sys.argv[1:]:
    txt = texte_visible(Path(f).read_text())
    hits = [m.group(0) for p in pats for m in re.finditer(r".{0,50}" + p + r".{0,50}", txt, re.I)]
    print(Path(f).name, len(hits)); [print("   ", h) for h in sorted(set(hits))]
