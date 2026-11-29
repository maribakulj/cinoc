"""D1 — point (4) : line_outcomes_status par pipeline, analyse decisions (si présente),
et texte du rapport (« classes non déclarées par l'archive ») FR/EN."""
import json, sys, re
from pathlib import Path
from cinoc.app.results import load_run_result
from cinoc.reports.renderer import default_report_renderer
from tests.adversarial.applicabilite_echecs._kit_revue import texte_visible
for f in sys.argv[1:]:
    d = json.load(open(f))
    st = sorted({(p["pipeline"], p["line_outcomes_status"], p["line_outcomes"] is not None) for p in d["pipelines"]})
    dec = [a["payload"] for a in d["analyses"] if a["payload"]["kind"] == "decisions"]
    print("==", Path(f).name, "| statuts:", st)
    for p in dec:
        print("   decisions:", [(r["pipeline"], r["status"], r.get("n_lines")) for r in p["pipelines"]])
    r = load_run_result(f)
    for lang, pat in (("fr", "classes non déclarées par l'archive"), ("en", "line classes not declared by the archive")):
        txt = texte_visible(default_report_renderer().render(r, lang=lang))
        i = txt.find(pat)
        print(f"   [{lang}] occurrences {txt.count(pat)} :", txt[max(0, i - 160): i + len(pat)] if i >= 0 else "—")
