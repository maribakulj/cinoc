"""Zéro shim (a) : un v7 d'avant N3 (code dev271, replay dresden.toutes de la
seconde revue), réduit à son analyse decisions, est-il relu ? Que rend le rapport ?
Usage : shim_ancien_v7.py <dresden.toutes.json> <sortie.json>"""
import json, re, sys
from cinoc.app.results import load_run_result
from cinoc.reports.renderer import default_report_renderer
from tests.adversarial.applicabilite_echecs._kit_revue import texte_visible
d = json.load(open(sys.argv[1])); print("schéma", d["schema_version"], d["manifest"]["code_version"])
d["analyses"] = [a for a in d["analyses"] if a["payload"]["kind"] == "decisions"]
json.dump(d, open(sys.argv[2], "w"))
r = load_run_result(sys.argv[2]); print("relu par load_run_result")
t = texte_visible(default_report_renderer().render(r, lang="fr"))
print(re.search(r"Pipeline Lignes Corrigées.{0,120}", t).group(0))
