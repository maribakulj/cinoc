import json, sys
a = json.load(open(sys.argv[1])); b = json.load(open(sys.argv[2]))
for k in a:
    if a[k] != b.get(k):
        if k == "manifest":
            diff = [m for m in set(a[k]) | set(b[k]) if a[k].get(m) != b[k].get(m)]
            print("manifest diffère sur", sorted(diff))
            for m in diff:
                if m in ("corpus",):
                    for i,(x,y) in enumerate(zip(a[k][m]['documents'], b[k][m]['documents'])):
                        if x != y: print("  doc", i, {kk:(x.get(kk), y.get(kk)) for kk in set(x)|set(y) if x.get(kk)!=y.get(kk)}); break
                elif m not in ("started_at","completed_at","run_id"):
                    print("  ", m, str(a[k].get(m))[:200], "=>", str(b[k].get(m))[:200])
        else:
            print("diffère :", k)
    else:
        print("identique :", k)
