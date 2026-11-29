"""M1 — D^M (macro_documents) d'une métrique à dénominateur d'hypothèse (air) dépend-il
de l'ordre des pipelines dans la spec ? Démo, ordre direct puis inversé."""
import tempfile
from pathlib import Path
from cinoc.app.demo import demo_run_spec, write_demo_corpus
from cinoc.app.modules.registry import ModuleRegistry, register_default_modules
from cinoc.app import run
reg = ModuleRegistry(); register_default_modules(reg)
for rev in (False, True):
    with tempfile.TemporaryDirectory() as t:
        s = demo_run_spec(write_demo_corpus(Path(t)))
        if rev:
            s = s.model_copy(update={"pipelines": tuple(reversed(s.pipelines))})
        r = run(s, registry=reg, code_version="x") if callable(run) else None
    for a in r.analyses:
        p = a.payload
        if getattr(p, "kind", None) == "comparison" and p.metric in ("air", "unanchored_trigrams") and a.view == "texte":
            print("inversé" if rev else "direct ", p.metric, [q.pipeline for q in r.pipelines if q.view == "texte"], "macro_documents =", p.global_support.macro_documents)
