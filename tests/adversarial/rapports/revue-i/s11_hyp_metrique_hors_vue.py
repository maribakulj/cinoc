"""S11 : hypothèse sur une métrique déclarée dans la vue mais que la vue ne note
pas (types incompatibles) : refus au chargement, ou erreur après le run ?"""
import tempfile
from pathlib import Path
from tests.adversarial.inference._inference import Doc, Hyp, monter, vue_texte
ROOT = Path(tempfile.mkdtemp())
docs = [Doc(id=f"d{i}", n=30, err={"A": 3, "B": 1}) for i in range(6)]
banc = monter(ROOT / "b", docs, ["A", "B"])
try:
    res = banc.executer(vue_texte("cer", "ner_f1"), hypotheses=[Hyp("ner_f1", "macro", "A", "B")], analyses=None)
    rows = [r for a in res.analyses if a.payload.kind == "paired_inference" for r in a.payload.rows]
    print("évalué :", [(r.metric, r.status, r.reason) for r in rows])
except Exception as exc:
    print(type(exc).__module__, type(exc).__name__, ":", exc)
