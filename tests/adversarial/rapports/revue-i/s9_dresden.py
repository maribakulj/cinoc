"""S9 : Dresden v7, Δ micro CER E5 − E0 sur D^μ_AB (observations complètes)."""
import json, sys, itertools
from cinoc.evaluation.sign_flip import sign_flip
raw = json.load(open(sys.argv[1]))
E5, E0 = "E5 · qwen2.5vl:3b (local)", "E0 · tesseract"
c = {}
for d in raw["documents"]:
    if d["view"] == "texte" and d["pipeline"] in (E0, E5):
        for s in d["scores"]:
            if s["metric"] == "cer":
                c.setdefault(d["document_id"], {})[d["pipeline"]] = (s["stat"], s["availability"], s["validity"])
for i in sorted(c):
    print(i, {p: (None if v[0] is None else (v[0]["substitutions"]+v[0]["deletions"]+v[0]["insertions"], v[0]["reference_length"]), v[1], v[2]) for p, v in c[i].items()})
both = [i for i in sorted(c) if all(c[i][p][0] is not None and c[i][p][1]=="available" and c[i][p][2]=="valid" for p in (E0,E5))]
e = [sum(c[i][E5][0][k] for k in ("substitutions","deletions","insertions")) - sum(c[i][E0][0][k] for k in ("substitutions","deletions","insertions")) for i in both]
n = [c[i][E0][0]["reference_length"] for i in both]
print("D^μ_AB :", both, "e =", e, "n =", n)
print("SF :", sign_flip(e, n, seed=0), "; min p possible = 2/2^%d = %s" % (len(both), 2/2**len(both)))
