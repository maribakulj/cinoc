"""Pannes externes aléatoires (SIGKILL par le parent), 3 workers, cycles
panne/reprise cumulés sur un même cache jusqu'à achèvement."""
from __future__ import annotations
import json, os, random, shutil, signal, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import importlib.util
spec = importlib.util.spec_from_file_location("drv", Path(__file__).parent / "c1_driver.py")
R = Path(__file__).parent; W = R / "w"; CORPUS = W / "corpus"
PY = str(R.parent / "refonte-venv/bin/python"); ENV = dict(os.environ, PYTHONPATH=os.environ.get("REPO", str(R.parent / "refonte")))
REF = json.loads((W / "ref.json").read_text())
sys.path.insert(0, os.environ.get("REPO", str(R.parent / "refonte")))
from cinoc.pipeline.types import StepRecord
import hashlib
def disk(cache):
    bad, recs = [], {}
    rd = cache / "records"
    if not rd.exists(): return recs, bad
    for f in rd.glob("*.json"):
        try: rec = StepRecord.model_validate_json(f.read_bytes())
        except Exception as e: bad.append(f.name); continue
        for a in rec.artifacts.values():
            p = cache / a.uri
            if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != a.content_hash: bad.append(a.uri)
        d = {a.document_id for a in rec.artifacts.values()}
        recs[(rec.step_id, d.pop() if d else "?")] = rec
    return recs, bad
random.seed(int(sys.argv[1]) if len(sys.argv) > 1 else 7)
problems = []
for trial in range(6):
    case = W / f"rnd{trial}"; shutil.rmtree(case, ignore_errors=True); case.mkdir(); cache = case / "cache"
    cycles = 0; executed = 0; lost_total = 0; repaid = 0
    while True:
        cycles += 1
        log = case / f"l{cycles}.log"
        before, _ = disk(cache)
        p = subprocess.Popen([PY, str(R / "c1_socle.py"), str(CORPUS), str(cache), "resume", str(log), "none", "3"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=dict(ENV, RUN_ID=f"c{cycles}"))
        delay = random.uniform(0.3, 2.5)
        try:
            out, _ = p.communicate(timeout=delay)
            finished = p.returncode == 0
        except subprocess.TimeoutExpired:
            p.send_signal(signal.SIGKILL); p.communicate(); finished = False
        recs, bad = disk(cache)
        L = log.read_text().splitlines() if log.exists() else []
        begun = [tuple(l.split()[1:3]) for l in L if l.startswith("BEGIN")]
        ended = {tuple(l.split()[1:3]) for l in L if l.startswith("END")}
        executed += len(begun)
        repaid += len([b for b in begun if b in before and before[b].outcome == "ok"])
        lost = ended - set(recs); lost_total += len(lost)
        if bad: problems.append((trial, cycles, "bad", bad))
        if len(lost) > 3: problems.append((trial, cycles, "lost>workers", sorted(lost)))
        if finished:
            res = json.loads(out)
            if res["v_brut"] != REF["v_brut"] or res["v_redresse"] != REF["v_redresse"]:
                problems.append((trial, "CER diff", res))
            break
        if cycles > 40: problems.append((trial, "no finish")); break
    tmps = len(list(cache.rglob("*.tmp")))
    print(f"essai {trial}: cycles={cycles} exécutions={executed} (12 nécessaires) perdues={lost_total} repayées={repaid} tmp résiduels={tmps}")
print("PROBLÈMES:", problems)
