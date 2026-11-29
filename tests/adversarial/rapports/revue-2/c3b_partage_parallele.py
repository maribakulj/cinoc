"""(b') `resume` à cache vide, deux workers : l'étape partagée s'exécute deux fois
(payée deux fois), le second record écrase le premier -> rescore diverge."""
from __future__ import annotations
import itertools, tempfile, threading
from pathlib import Path
from cinoc.app import run
from cinoc.app.resume import ResumeStore
from tests.adversarial.applicabilite_echecs._kit import corpus, spec, text_view, per_document
from tests.adversarial.etape._etape import Brique, etape, pipeline, registre, T

tmp = Path(tempfile.mkdtemp()); cnt = itertools.count(); barrier = threading.Barrier(2, timeout=5)
def lire(a):
    i = next(cnt)
    barrier.wait()          # les deux pipelines sont dans l'étape en même temps
    return ["le chat", "le chien"][i % 2]
vlm = Brique("ce_vlm", lire)
c = corpus(tmp, {"d1": "le chat"})
s = spec(c, [pipeline("A", etape("lire", vlm)), pipeline("B", etape("lire", vlm))], [text_view("v")])
cache = tmp / "cache"
r1 = run(s, registry=registre(vlm), code_version="ce", resume_store=ResumeStore(cache), mode="resume", max_workers=2)
print("appels :", len(vlm.appels), [per_document(r1, p, "d1", view="v").value for p in "AB"])
r2 = run(s, registry=registre(Brique("ce_vlm", lambda a: 1/0)), code_version="ce", resume_store=ResumeStore(cache), mode="rescore", max_workers=1)
print("rescore :", [per_document(r2, p, "d1", view="v").value for p in "AB"])
