import json, subprocess, sys, hashlib
from pathlib import Path
W = Path("w"); ref = json.loads((W/"ref.json").read_text())
def lev(a, b):
    prev = list(range(len(b)+1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j]+1, cur[j-1]+1, prev[j-1]+(ca != cb)))
        prev = cur
    return prev[-1]
def tess(p):
    o = subprocess.run(["tesseract", str(p), "stdout", "-l", "fra", "--psm", "6"], capture_output=True, check=True).stdout.decode()
    return " ".join(o.split())
cache = W/"k_none"/"cache"
recs = [json.loads(f.read_text()) for f in (cache/"records").glob("*.json")]
for i in range(4):
    gt = " ".join((W/"corpus"/f"p{i}.gt.txt").read_text().split())
    brut = tess(W/"corpus"/f"p{i}.png")
    prep = next(r for r in recs if r["step_id"] == "prep" and r["artifacts"]["image"]["document_id"] == f"p{i}")
    img = cache / prep["artifacts"]["image"]["uri"]
    red = tess(img)
    print(f"p{i}", lev(gt, brut)/len(gt), ref["v_brut"][f"p{i}"], "|", lev(gt, red)/len(gt), ref["v_redresse"][f"p{i}"])
