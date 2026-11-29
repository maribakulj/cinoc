"""R13 — points (2) et (3) de la 4e validation. Oracle : JSON seul + scipy.
Pour chaque payload ``inference`` : support = documents où toutes les observations
principales de la famille existent ET où la RÉFÉRENCE définit le scalaire (D^M) ;
n_documents, test (wilcoxon k=2 / friedman k≥3, réglages scipy par défaut), p brute,
rangs moyens recalculés. Scalaire ``significance_p`` = même p. Pour chaque
``comparison`` : global_support.document_macro = moyenne exacte (Fraction) par
document sur macro_documents, quelle que soit la pondération ; macro_documents = D^M.
Usage : python r13_rangs_dm.py <run_result.json> [...]"""
import json, sys, collections
from fractions import Fraction
import numpy as np
from scipy import stats as sst
sys.path.insert(0, "/tmp/claude-0/-home-user-cinoc/ba51ebd3-028f-5e81-8193-80881c86be9f/scratchpad/revue-1ab-3")
sys.path.insert(0, "/tmp/claude-0/-home-user-cinoc/ba51ebd3-028f-5e81-8193-80881c86be9f/scratchpad/revue-1ab-4")
from r01_recalcul_v7 import F, ref_defines, reg
from r12_macro_comparaison import obs_of  # noqa  (exécute r12 sur argv vide : rien)

tot_bad = 0
for path in sys.argv[1:]:
    d = json.load(open(path))
    obs, vals = obs_of(d)
    fam = collections.defaultdict(list)
    for pp in d["pipelines"]:
        if pp["pipeline"] not in fam[pp["view"]]:
            fam[pp["view"]].append(pp["pipeline"])
    docs_order = []
    for doc in d["documents"]:
        if doc["document_id"] not in docs_order:
            docs_order.append(doc["document_id"])
    bad = n = 0; blanks = 0
    sig = {s["metric"]: s["value"] for s in d.get("cross_engine", [])}
    for a in d["analyses"]:
        p = a["payload"]; v = a["view"]
        if p["kind"] == "inference":
            m = p["metric"]; pipes = fam[v]
            fin = reg.document_metric(m).finalize.__name__
            rows = []; dm = []; excl_blank = 0
            for k in docs_order:
                st = [obs[(v, m, q)].get(k) for q in pipes]
                vv = [vals[(v, m, q)].get(k) for q in pipes]
                if any(s is None for s in st) or any(x is None for x in vv):
                    continue
                if not ref_defines(st[0]):
                    excl_blank += 1; continue
                dm.append(k); rows.append([float(F(s, fin)[0]) if F(s, fin)[0] is not None else None for s in st])
            blanks += excl_blank
            rows_ok = [r for r in rows if None not in r]
            msgs = []
            if p["n_documents"] != len(rows_ok):
                msgs.append(f"n {p['n_documents']} vs {len(rows_ok)}")
            # p brute
            exp_p = None
            if len(pipes) >= 2 and len(rows_ok) >= 2:
                X = np.asarray(rows_ok)
                try:
                    if len(pipes) == 2:
                        exp_p = float(sst.wilcoxon(X[:, 0], X[:, 1]).pvalue)
                    else:
                        exp_p = float(sst.friedmanchisquare(*X.T).pvalue)
                except ValueError:
                    exp_p = None
                if exp_p is not None and np.isnan(exp_p):
                    exp_p = None
            pub = p["p_value"]
            if (pub is None) != (exp_p is None) or (pub is not None and abs(pub - min(1, max(0, exp_p))) > 1e-12):
                if not (pub is None and p["not_computed"]):
                    msgs.append(f"p {pub} vs scipy {exp_p}")
            if p["mean_ranks"]:
                r = sst.rankdata(np.asarray(rows_ok), axis=1).mean(axis=0)
                for mr in p["mean_ranks"]:
                    if abs(r[pipes.index(mr["pipeline"])] - mr["mean_rank"]) > 1e-12:
                        msgs.append(f"rang {mr}")
            key = f"{v}:{m}:significance_p"
            if key in sig and (sig[key] is None) != (pub is None or p["test"] is None):
                pass
            if key in sig and sig[key] is not None and pub is not None and abs(sig[key] - pub) > 1e-12:
                msgs.append(f"significance_p {sig[key]} vs {pub}")
            n += 1
            if msgs:
                bad += 1; print("  INF", v, m, msgs)
        if p["kind"] == "comparison":
            m = p["metric"]; g = p["global_support"]
            if not g["micro"]:
                continue
            fin = reg.document_metric(m).finalize.__name__
            pipes = list(g["micro"])
            common = [k for k in docs_order if all(obs[(v, m, q)].get(k) is not None for q in pipes)]
            dmd = [k for k in common if ref_defines(obs[(v, m, pipes[0])][k])]
            msgs = []
            if g["macro_documents"] is None:
                if reg.document_metric(m).macro: msgs.append("macro_documents None pour une métrique à macro")
                dmd_cmp = None
            elif list(g["macro_documents"]) != dmd:
                msgs.append(f"D^M {g['macro_documents']} vs {dmd}")
            if "document_macro" not in g:
                msgs.append("document_macro absent")
            else:
                for q in pipes:
                    xs = [F(obs[(v, m, q)][k], fin)[0] for k in dmd]
                    xs = [x for x in xs if x is not None]
                    exp = float(sum(xs, Fraction(0)) / len(xs)) if xs else None
                    if not reg.document_metric(m).macro:
                        exp = None
                    if g["document_macro"].get(q) != exp:
                        msgs.append(f"document_macro {q} {g['document_macro'].get(q)} vs {exp}")
            n += 1
            if msgs:
                bad += 1; print("  CMP", v, m, msgs[:3])
    tot_bad += bad
    print(f"{path.split('/')[-1]} ({d['manifest']['failure_policy']}) : {n} contrôles, {bad} écarts ; pages à réf. vide écartées du test (somme sur payloads) : {blanks}")
sys.exit(1 if tot_bad else 0)
