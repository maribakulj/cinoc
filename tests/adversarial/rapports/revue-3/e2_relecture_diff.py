import json, sys, tempfile, difflib
from pathlib import Path
from tests.adversarial.applicabilite_echecs._kit import (TextBrick, corpus, registry_with, step, pipeline, text_view, spec, fixed)
from cinoc.app import run
from cinoc.app.resume import ResumeStore
from cinoc.app.archive import Archive
from tests.adversarial.identite._identite import monter_campagne
base = Path(tempfile.mkdtemp(prefix="e2-")); (base / "corpus").mkdir()
A = TextBrick("ce_A", fixed({"d0": "le chat dart", "d1": "x"}))
sp = spec(corpus(base / "corpus", {"d0": "le chat dort", "d1": "abc"}), [pipeline("pA", step("s", "ce_A"))], [text_view()])
r = run(sp, registry=registry_with(A), code_version="ce", max_workers=1, resume_store=ResumeStore(base / "cache"))
a = Archive.seal(cache=base / "cache", spec=sp, result=r, destination=base / "arch")
x, y = r.model_dump_json(indent=1), a.run_result.model_dump_json(indent=1)
print("égal objet:", r == a.run_result, "| json égal:", x == y)
for l in list(difflib.unified_diff(x.splitlines(), y.splitlines(), lineterm="", n=2))[:40]: print(l)
# campagne du banc
c = monter_campagne(base / "camp")
a2 = Archive.seal(cache=c.cache, spec=c.spec, result=c.resultat, destination=base / "arch2")
print("campagne du banc json égal:", c.resultat.model_dump_json() == a2.run_result.model_dump_json())
