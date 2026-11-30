"""Coûts séparés : initial (définition calculée), marginal par document, validation ;
nombre de fichiers réellement hachés (hors cache de processus) par run ; taille du cache."""
import sys, tempfile, time, statistics, json
from pathlib import Path
sys.argv = [sys.argv[0], sys.argv[1]]
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # scratchpad
from perf_t2 import build, Fake, ModuleRegistry, register_default_modules, ResumeStore, run, T
import cinoc.pipeline.closure as cl
import cinoc.pipeline.environment as env
import cinoc.app.resume as rs
hashed = []
real = cl.file_sha256
import hashlib
orig_new = cl.hashlib.sha256
def counting(path):
    st = path.stat(); key = (str(path), st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino)
    if key not in cl._SHA_BY_STAT: hashed.append(str(path))
    return real(path)
cl.file_sha256 = counting
T_def = []; T_val = []; T_snap = []
od = env.IdentityProbe.computed_definition
def cd(self, *a, **k):
    t = time.perf_counter(); r = od(self, *a, **k); T_def.append(time.perf_counter() - t); return r
env.IdentityProbe.computed_definition = cd
orf = rs.ResumeStore.refusals
def rf(*a, **k):
    t = time.perf_counter(); r = orf(*a, **k); T_val.append(time.perf_counter() - t); return r
rs.ResumeStore.refusals = staticmethod(rf)
osn = env.IdentityProbe.snapshot
def sn(self, *a, **k):
    t = time.perf_counter(); r = osn(self, *a, **k); T_snap.append(time.perf_counter() - t); return r
env.IdentityProbe.snapshot = sn
def trial(n, fresh_process_cache):
    if fresh_process_cache: cl._SHA_BY_STAT.clear()
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t); spec = build(tmp, n)
        reg = ModuleRegistry(); register_default_modules(reg)
        reg.register_builder("fka", lambda kw: Fake("fka:x", T.IMAGE, T.RAW_TEXT))
        reg.register_builder("fkb", lambda kw: Fake("fkb:x", T.RAW_TEXT, T.CORRECTED_TEXT))
        res = {}
        for mode in ("fresh", "resume"):
            hashed.clear(); T_def.clear(); T_val.clear(); T_snap.clear()
            t0 = time.perf_counter()
            run(spec, registry=reg, code_version="p", max_workers=1, resume_store=ResumeStore(tmp / "cache"), mode=mode)
            res[mode] = {"total_ms": round((time.perf_counter() - t0) * 1000), "def_ms": round(sum(T_def) * 1000, 1),
                         "snap_ms": round(sum(T_snap) * 1000, 1), "n_snap": len(T_snap),
                         "valid_ms": round(sum(T_val) * 1000, 1), "n_valid": len(T_val),
                         "fichiers_haches": len(hashed), "distincts": len(set(hashed))}
        size = sum(f.stat().st_size for f in (tmp / "cache").rglob("*") if f.is_file())
        envs = len(list((tmp / "cache" / "environments").iterdir()))
        res["cache_ko"] = round(size / 1024); res["environnements"] = envs
        return res
trial(5, True)
for n in (50, 200):
    print(n, "processus neuf:", json.dumps(trial(n, True)))
    print(n, "processus chaud:", json.dumps(trial(n, False)))
