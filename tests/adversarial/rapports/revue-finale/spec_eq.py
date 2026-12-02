import json, sys
from pathlib import Path
from cinoc.app.loader import load_run_spec
yaml_path, archive = sys.argv[1], Path(sys.argv[2])
spec = load_run_spec(yaml_path)
arch = json.loads((archive / "data" / "spec.json").read_text())
mine = json.loads(spec.model_dump_json())
for k in sorted(set(mine) | set(arch)):
    if k == "corpus":
        a, b = mine[k], arch[k]
        for kk in set(a) | set(b):
            if kk == "documents":
                diffs = set()
                for x, y in zip(a[kk], b[kk]):
                    for f in set(x) | set(y):
                        if x.get(f) != y.get(f): diffs.add(f)
                print("corpus.documents : champs différents", sorted(diffs), len(a[kk]), len(b[kk]))
            elif a.get(kk) != b.get(kk): print("corpus."+kk, "diffère")
    else:
        print(k, "identique" if mine.get(k) == arch.get(k) else "DIFFÈRE")
