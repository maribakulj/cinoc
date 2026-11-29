"""SIGINT (Ctrl-C, sans gestionnaire dans la CLI) pendant un run à 3 workers :
la file est-elle arrêtée ? les unités en vol continuent-elles leurs étapes aval ?"""
import json, os, signal, subprocess, sys, time
from pathlib import Path
R = Path(__file__).parent; W = R / "w"; PY = str(R.parent / "refonte-venv/bin/python")
ENV = dict(os.environ, PYTHONPATH=os.environ["REPO"])
for delay in (1.0, 1.2, 1.4, 1.8):
    case = W / f"sigint_{delay}"; import shutil; shutil.rmtree(case, ignore_errors=True); case.mkdir()
    log = case / "l.log"
    p = subprocess.Popen([PY, str(R / "c1_socle.py"), str(W / "corpus"), str(case / "cache"), "resume", str(log), "none", "3"], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(delay); t_sig = time.time(); p.send_signal(signal.SIGINT)
    note = (case / "sig").write_text(str(t_sig))
    out, err = p.communicate(timeout=120)
    L = log.read_text().splitlines() if log.exists() else []
    recs = list((case / "cache" / "records").glob("*.json"))
    print(f"délai {delay}s : rc={p.returncode} BEGIN={sum(l.startswith('BEGIN') for l in L)} END={sum(l.startswith('END') for l in L)} records={len(recs)} ; fin stderr: {err.strip().splitlines()[-1][:100] if err.strip() else ''}")
    after = [l.split()[0] + " " + l.split()[1] + " " + l.split()[2] for l in L if l.startswith(("BEGIN", "END")) and float(l.split()[-1]) > t_sig]
    print("    après SIGINT :", after)
