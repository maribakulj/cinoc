"""Recalcul indépendant (DP à la main, Fraction) des statistiques et agrégats d'une
archive scellée, depuis ses seuls fichiers ; puis reproduce() réseau et corpus retirés."""
import json, shutil, socket, tempfile
from fractions import Fraction
from pathlib import Path
from tests.adversarial.identite._identite import monter_campagne
from cinoc.app.archive import Archive

def dp(ref, hyp):
    # coût minimal, puis max S parmi les optima (règle canonique P1) ; renvoie (S, D, I)
    n, m = len(ref), len(hyp)
    best = [[None]*(m+1) for _ in range(n+1)]
    for i in range(n+1):
        for j in range(m+1):
            if i == 0 and j == 0: best[i][j] = (0, 0, 0, 0); continue
            c = []
            if i: e = best[i-1][j]; c.append((e[0]+1, -e[1], e[1], e[2]+1, e[3]))
            if j: e = best[i][j-1]; c.append((e[0]+1, -e[1], e[1], e[2], e[3]+1))
            if i and j:
                e = best[i-1][j-1]; sub = ref[i-1] != hyp[j-1]
                c.append((e[0]+sub, -(e[1]+sub), e[1]+sub, e[2], e[3]))
            k = min(c)
            best[i][j] = (k[0], k[2], k[3], k[4])
    _, s, d, ins = best[n][m]
    return s, d, ins

base = Path(tempfile.mkdtemp(prefix="d1-"))
camp = monter_campagne(base / "c")
dest = base / "archive"
a = Archive.seal(cache=camp.cache, spec=camp.spec, result=camp.resultat, destination=dest)
root = a.root_fingerprint
shutil.rmtree(camp.dossier / "corpus"); shutil.rmtree(camp.cache)
def refuse(*a, **k): raise OSError("réseau coupé")
socket.getaddrinfo = refuse; socket.socket.connect = refuse
data = dest / "data"
spec = json.loads((data / "spec.json").read_text())
obs = json.loads((data / "observations.json").read_text())
rr = json.loads((data / "run_result.json").read_text())
gts = {d["id"]: (data / d["ground_truths"][0]["uri"]).read_text() for d in spec["corpus"]["documents"]}
ok = True; totals = {}
for u in obs["units"]:
    rec = u["steps"][-1]
    art = next(iter(rec["artifacts"].values()))
    hyp = (data / art["uri"]).read_text()
    s, d, i = dp(gts[u["document_id"]], hyp)
    pub = next(x for x in rr["documents"] if x["document_id"] == u["document_id"] and x["pipeline"] == u["pipeline"])["scores"][0]
    st = pub["stat"]
    same = (st["substitutions"], st["deletions"], st["insertions"], st["reference_length"]) == (s, d, i, len(gts[u["document_id"]]))
    val = Fraction(s + d + i, len(gts[u["document_id"]]))
    ok &= same and float(val) == pub["value"]
    t = totals.setdefault(u["pipeline"], [0, 0]); t[0] += s + d + i; t[1] += len(gts[u["document_id"]])
    print(u["pipeline"], u["document_id"], "stat", (s, d, i), "publié", (st["substitutions"], st["deletions"], st["insertions"]), "valeur", float(val), pub["value"])
for p in rr["pipelines"]:
    agg = p["conditional_aggregate"]
    print(p["pipeline"], "agrégat publié", json.dumps(agg, sort_keys=True)[:300])
    print("   recalcul micro", float(Fraction(*totals[p["pipeline"]])))
print("stats identiques:", ok)
rep = Archive.open(dest, anchor=root).reproduce()
print("reproduce OK ; derived_from =", rep.manifest.derived_from == root)
