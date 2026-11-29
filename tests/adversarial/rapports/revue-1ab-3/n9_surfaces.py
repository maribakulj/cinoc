"""N9 — toutes les surfaces qui affichent un agrégat principal : l'autre qualité
y est-elle, quand elle diffère ? Banc : v4 (A partielle d1 + échec d0) sous les deux
politiques ; pour la section structure, le même JSON avec la métrique renommée
region_cer (la section ne lit que le nom). Surfaces : chaque section du rapport,
compare (cinoc compare), widget, CSV."""
import json, re, sys
from cinoc.evaluation.result import RunResult
from cinoc.reports.section import SectionContext
from cinoc.reports.sections.structure import StructureSection
from cinoc.reports.compare import render_comparison
from cinoc.reports.csv_export import run_result_csv
from cinoc.reports.renderer import default_report_renderer
from tests.adversarial.applicabilite_echecs._kit_revue import texte_visible
for path in sys.argv[1:]:
    r = RunResult.model_validate_json(open(path).read())
    pol = r.manifest.failure_policy
    A = next(p for p in r.pipelines if p.pipeline == "A")
    pr = {s.metric: s for s in r.principal_aggregate(A)}; ot = {s.metric: s for s in r.other_aggregate(A)}
    print(f"== {pol}: A cer principal={pr['cer'].value:.4f} {pr['cer'].support}/{pr['cer'].expected} autre={ot['cer'].value:.4f} {ot['cer'].support}/{ot['cer'].expected}")
    # structure
    d = json.loads(r.model_dump_json())
    for p in d["pipelines"]:
        for q in ("conditional_aggregate", "operational_aggregate"):
            for s in p[q]:
                if s["metric"] == "cer": s["metric"] = "region_cer"
    rs = RunResult.model_validate(d)
    t = texte_visible(StructureSection().render(rs, SectionContext(lang="fr")))
    print("  structure :", re.search(r"Pipeline Region-F1.{0,120}", t).group(0))
    # compare (A contre lui-même)
    t = texte_visible(render_comparison(r, r, lang="fr") if "lang" in render_comparison.__code__.co_varnames else render_comparison(r, r))
    print("  compare :", re.search(r".{0,30}\bA\b texte cer.{0,80}", t).group(0) if re.search(r"\bA\b texte cer", t) else t[:300])
    csv = run_result_csv(r).splitlines()
    print("  csv :", [l for l in csv if l.startswith("aggregate,texte,A,,cer,")])
