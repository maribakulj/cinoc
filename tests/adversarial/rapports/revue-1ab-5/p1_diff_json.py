"""P1 — diff champ à champ de deux RunResult JSON (chemins des feuilles qui diffèrent)."""
import json, sys
def walk(a, b, path, out):
    if type(a) != type(b):
        out.append((path, a, b)); return
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b: out.append((f"{path}.{k}", a.get(k, "<absent>"), b.get(k, "<absent>")))
            else: walk(a[k], b[k], f"{path}.{k}", out)
    elif isinstance(a, list):
        if len(a) != len(b): out.append((path + "[len]", len(a), len(b))); return
        for i, (x, y) in enumerate(zip(a, b)): walk(x, y, f"{path}[{i}]", out)
    elif a != b:
        out.append((path, a, b))
a, b = (json.load(open(f)) for f in sys.argv[1:3])
out = []; walk(a, b, "", out)
print(f"{len(out)} différence(s)")
for p, x, y in out[:40]:
    print(" ", p, "|", str(x)[:80], "→", str(y)[:80])
