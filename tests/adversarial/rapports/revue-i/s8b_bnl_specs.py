"""S8b : prévision v8 avec les grappes **déclarées par la spec** (bnl-sans-cle.yaml),
sur le JSON v7 brut ; ce que produirait le code (unités triées par plus petit id)."""
import itertools, json, sys
from fractions import Fraction as F
import yaml
from cinoc.evaluation.sign_flip import sign_flip, draws_for
from cinoc.evaluation.inference import no_rejection_possible
spec = yaml.safe_load(open(sys.argv[2]))
cl = {d["id"]: d.get("cluster") for d in spec["corpus"]["documents"]}
print("population :", spec["corpus"].get("target_population"), "| pondération :", spec["corpus"].get("cluster_weighting"))
raw = json.load(open(sys.argv[1]))
E5, E0 = "E5 · qwen2.5vl:3b (local)", "E0 · tesseract"
c = {}
for d in raw["documents"]:
    if d["view"] == "texte" and d["pipeline"] in (E0, E5):
        for s in d["scores"]:
            if s["metric"] == "cer":
                st = s["stat"]; c.setdefault(d["document_id"], {})[d["pipeline"]] = (st["substitutions"] + st["deletions"] + st["insertions"], st["reference_length"])
groups = {}
for i in sorted(c):
    groups.setdefault(cl[i], []).append(i)
order = sorted(groups, key=lambda g: min(groups[g]))
eg = [sum(c[i][E5][0] - c[i][E0][0] for i in groups[g]) for g in order]
ng = [sum(c[i][E0][1] for i in groups[g]) for g in order]
k = sum(1 for s in itertools.product((1, -1), repeat=5) if abs(sum(a * b for a, b in zip(s, eg))) >= abs(sum(eg)))
print("grappes :", [(g, len(groups[g])) for g in order], "e_g", eg, "n_g", ng)
print("oracle : Δ =", sum(eg), "/", sum(ng), "; p =", k, "/ 32 =", k / 32, "; n_nonzero =", sum(x != 0 for x in eg), "; aucun rejet possible (m=1) :", no_rejection_possible(sum(x != 0 for x in eg), 1))
print("code   :", sign_flip(eg, ng, seed=0))
