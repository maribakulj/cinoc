"""Pilote : pannes SIGKILL à chaque point de la séquence P14 (et après chaque
exécution de module), puis reprise ; vérifie F5, « aucune étape payée perdue »,
« reprise sans repayer l'amont », CER = référence, reread/produced_in exacts."""
from __future__ import annotations
import hashlib, json, os, random, shutil, signal, subprocess, sys, time
from pathlib import Path

R = Path(__file__).parent
PY = str(R.parent / "venv/bin/python")
ENV = dict(os.environ, PYTHONPATH=os.environ.get("REPO", str(R.parent / "refonte")))
W = R / "w"; CORPUS = W / "corpus"
REF = json.loads((W / "ref.json").read_text())

def go(cache, mode, log, kill="none", workers=1, run_id="r"):
    env = dict(ENV, RUN_ID=run_id)
    p = subprocess.run([PY, str(R / "c1_socle.py"), str(CORPUS), str(cache), mode, str(log), kill, str(workers)],
                       capture_output=True, text=True, env=env)
    return p

def lines(log):
    return log.read_text().splitlines() if log.exists() else []

def disk(cache):
    """(records valides {(step, doc): record}, défauts)"""
    from cinoc.pipeline.types import StepRecord
    bad, recs = [], {}
    for f in sorted((cache / "records").glob("*.json")):
        try:
            raw = json.loads(f.read_bytes()); ref = raw.pop("environment")
            envf = cache / "environments" / (ref["sha256"] + ".json")
            if not envf.is_file() or hashlib.sha256(envf.read_bytes()).hexdigest() != ref["sha256"]:
                bad.append(f"environnement absent/partiel {f.name}"); continue
            rec = StepRecord.model_validate(raw)
        except Exception as e:  # noqa: BLE001
            bad.append(f"record illisible {f.name}: {e!r}"[:200]); continue
        if f.stem != rec.lookup_key:
            bad.append(f"nom ≠ clé {f.name}")
        docs = {a.document_id for a in rec.artifacts.values()}
        for a in rec.artifacts.values():
            p = cache / a.uri
            if not p.is_file():
                bad.append(f"blob absent {a.uri}"); continue
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            if h != a.content_hash or not p.name.startswith(h):
                bad.append(f"blob partiel/altéré {a.uri}")
        doc = docs.pop() if len(docs) == 1 else "?"
        recs[(rec.step_id, doc)] = rec
    tmps = [str(p.relative_to(cache)) for p in cache.rglob("*.tmp")]
    return recs, bad, tmps

sys.path.insert(0, os.environ.get("REPO", str(R.parent / "refonte")))
points = ["none"] + [f"replace:{i}" for i in range(1, 33)] + [f"fsync:{i}" for i in range(1, 50, 3)] + [f"exec_end:{i}" for i in range(1, 13)]
fails = []
summary = []
for kp in points:
    case = W / ("k_" + kp.replace(":", "_")); shutil.rmtree(case, ignore_errors=True); case.mkdir()
    cache = case / "cache"
    p1 = go(cache, "resume", case / "l1.log", kp, run_id="tue")
    killed = p1.returncode == -signal.SIGKILL
    if kp != "none" and not killed:
        summary.append((kp, "pas tué (point non atteint)", p1.returncode)); 
        if p1.returncode != 0: fails.append((kp, "run1", p1.stderr[-500:]))
        continue
    recs, bad, tmps = disk(cache)
    ended = {tuple(l.split()[1:3]) for l in lines(case / "l1.log") if l.startswith("END")}
    lost = sorted(ended - set(recs))
    p2 = go(cache, "resume", case / "l2.log", run_id="reprise")
    if p2.returncode != 0:
        fails.append((kp, "reprise", p2.stderr[-800:])); continue
    out = json.loads(p2.stdout)
    tmps_after = [str(p.relative_to(cache)) for p in cache.rglob("*.tmp")]
    rerun = {tuple(l.split()[1:3]) for l in lines(case / "l2.log") if l.startswith("BEGIN")}
    repaid = sorted(rerun & {k for k, r in recs.items() if r.outcome in ("ok", "truncated")})
    # reread / produced_in exacts
    wrong = []
    for doc, steps in out["steps"].items():
        for sid, outcome, reread, produced in steps:
            had = (sid, doc) in recs
            if reread != had: wrong.append(("reread", doc, sid, reread, had))
            exp = "tue" if had else "reprise"
            if produced[0] != exp: wrong.append(("produced_in", doc, sid, produced, exp))
    same = out["v_brut"] == REF["v_brut"] and out["v_redresse"] == REF["v_redresse"]
    p3 = go(cache, "rescore", case / "l3.log", run_id="relu")
    out3 = json.loads(p3.stdout) if p3.returncode == 0 else None
    begins3 = [l for l in lines(case / "l3.log") if l.startswith("BEGIN")]
    same3 = out3 is not None and out3["v_brut"] == REF["v_brut"] and out3["v_redresse"] == REF["v_redresse"]
    row = dict(kp=kp, killed=killed, records=len(recs), bad=bad, tmps=len(tmps), tmps_after_reprise=len(tmps_after), lost=lost,
               repaid=repaid, wrong=wrong, same=same, rescore_ok=same3, rescore_exec=len(begins3))
    summary.append(row)
    if bad or tmps_after or len(lost) > 1 or repaid or wrong or not same or not same3 or begins3:
        fails.append(row)
for s in summary: print(s if isinstance(s, tuple) else {k: v for k, v in s.items() if v not in ([], 0, False) or k in ("records", "killed", "same")})
print("ÉCHECS:", json.dumps(fails, default=str, ensure_ascii=False, indent=1))
