"""R12 — complète r09 : macro et D^M des supports apparié et global (grappes comprises),
tri global (micro, sens de higher_is_better), et, pour chaque payload ``inference``,
n_documents et rangs moyens recalculés (scipy.stats.rankdata) depuis les valeurs par
document de l'agrégat principal. Oracle : JSON seul, Fraction, aucune fonction de
cinoc.evaluation.aggregation/comparison/inference.
Usage : python r12_macro_comparaison.py <run_result.json> [...]"""
import json, sys, collections
from fractions import Fraction
import numpy as np
from scipy import stats as sst
sys.path.insert(0, "/tmp/claude-0/-home-user-cinoc/ba51ebd3-028f-5e81-8193-80881c86be9f/scratchpad/revue-1ab-3")
from r01_recalcul_v7 import F, ref_defines, add, reg

def obs_of(d):
    pol = d["manifest"]["failure_policy"]
    obs = collections.defaultdict(dict)
    vals = collections.defaultdict(dict)
    for doc in d["documents"]:
        for s in doc["scores"]:
            vals[(doc["view"], s["metric"], doc["pipeline"])][doc["document_id"]] = s.get("value")
            if s["applicability"] != "applicable":
                continue
            if pol == "exclude":
                st = s["stat"] if (s["availability"] == "available" and s["validity"] == "valid") else None
            elif s["availability"] == "gt_unreadable":
                st = None
            elif s["availability"] == "available":
                st = s["stat"] if s["validity"] == "valid" else s["stat_partielle"]
            else:
                st = s["stat_vide"]
            obs[(doc["view"], s["metric"], doc["pipeline"])][doc["document_id"]] = st
    return obs, vals

def macro(stats_by_doc, docs, fin, weighting, clusters):
    groups = collections.defaultdict(list)
    for k in docs:
        v = F(stats_by_doc[k], fin)[0]
        if v is None:
            continue
        key = (("d", clusters[k]) if clusters.get(k) is not None else ("s", k)) if weighting == "cluster" else ("all",)
        groups[key].append(Fraction(v))
    if not groups:
        return None
    if weighting == "cluster":
        return float(sum(sum(g) / len(g) for g in groups.values()) / len(groups))
    allv = [x for g in groups.values() for x in g]
    return float(sum(allv) / len(allv))

for path in sys.argv[1:]:
    d = json.load(open(path))
    obs, vals = obs_of(d)
    clusters = {doc["document_id"]: doc.get("cluster") for doc in d["documents"]}
    weighting = next((p.get("cluster_weighting") for p in d["pipelines"] if p.get("cluster_weighting")), "document")
    bad = n = 0
    for a in d["analyses"]:
        p = a["payload"]
        if p["kind"] != "comparison":
            continue
        m = p["metric"]; dm = reg.document_metric(m); fin = dm.finalize.__name__
        def check(pipes, sup):
            global bad, n
            series = [obs[(a["view"], m, q)] for q in pipes]
            common = sorted(set.intersection(*[{k for k, v in s.items() if v is not None} for s in series]))
            mdocs = [k for k in common if ref_defines(series[0][k])]
            ok = sorted(sup["macro_documents"]) == mdocs
            if not ok: print("   D^M", a["view"], m, pipes, sorted(sup["macro_documents"]), mdocs)
            for q, s in zip(pipes, series):
                exp = macro(s, mdocs, fin, weighting, clusters) if dm.macro else None
                pub = sup["macro"].get(q)
                if exp != pub:
                    ok = False; print("   macro", a["view"], m, q, pub, exp)
            n += 1; bad += not ok
            return common
        for pr in p["pairs"]:
            check([pr["a"], pr["b"]], pr)
        g = p["global_support"]
        if g["micro"]:
            pipes = sorted(g["micro"])
            check(pipes, g)
            sign = -1.0 if dm.spec.higher_is_better else 1.0
            exp_rank = tuple(sorted([q for q in pipes if g["micro"][q] is not None], key=lambda q: (sign * g["micro"][q], q)))
            n += 1
            if tuple(g["ranking"]) != exp_rank:
                bad += 1; print("   tri", a["view"], m, g["ranking"], exp_rank)
    ninf = binf = 0
    for a in d["analyses"]:
        p = a["payload"]
        if p["kind"] != "inference":
            continue
        pipes = sorted({q for (v, mm, q) in vals if v == a["view"] and mm == p["metric"] and (v, mm, q) in obs})
        # famille = pipelines ayant une entrée d'agrégat dans la vue
        fam = sorted({pp["pipeline"] for pp in d["pipelines"] if pp["view"] == a["view"]})
        cols = [vals[(a["view"], p["metric"], q)] for q in fam]
        docs = sorted(set.intersection(*[set(c) for c in cols])) if cols else []
        rows = [[c[k] for c in cols] for k in docs if all(c[k] is not None for c in cols)]
        ninf += 1
        ok = p["n_documents"] == len(rows)
        if p["mean_ranks"]:
            r = sst.rankdata(np.asarray(rows, dtype=float), axis=1).mean(axis=0)
            exp = {q: float(x) for q, x in zip(fam, r)}
            for mr in p["mean_ranks"]:
                if abs(exp[mr["pipeline"]] - mr["mean_rank"]) > 1e-12:
                    ok = False
        if not ok:
            binf += 1; print("   inference", a["view"], p["metric"], p["n_documents"], len(rows))
    print(f"{path.split('/')[-1]} ({d['manifest']['failure_policy']}, {weighting}) : supports {n}, écarts {bad} ; inference {ninf}, écarts {binf}")
