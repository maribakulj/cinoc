"""D6 à la tête : Ctrl-C (SIGINT) sur `cinoc run --workers 3 --resume-dir` :
aucune étape ne démarre après le signal ; records cohérents ; reprise."""
import json, os, shutil, signal, subprocess, sys, time, yaml, hashlib
from pathlib import Path
R = Path(__file__).parent; W = R / "w"; PY = sys.executable
corpus = W / "corpus"
cfg = {"corpus": {"name": "c", "documents": [{"id": f"p{i}", "image_uri": f"corpus/p{i}.png", "ground_truths": [{"type": "raw_text", "uri": f"corpus/p{i}.gt.txt"}]} for i in range(4)]},
       "pipelines": [{"name": "ablation_deskew", "initial_inputs": ["image"], "steps": [
           {"id": "brut", "kind": "ocr", "adapter_name": "tesseract:fra", "input_types": ["image"], "output_types": ["raw_text"]},
           {"id": "prep", "kind": "preprocess", "adapter_name": "preprocess:deskew", "input_types": ["image"], "output_types": ["image"]},
           {"id": "redresse", "kind": "ocr", "adapter_name": "tesseract:fra", "input_types": ["image"], "output_types": ["raw_text"], "inputs_from": {"image": "prep"}}]}],
       "evaluation": {"views": [{"name": "v_brut", "candidate_types": ["raw_text"], "metric_names": ["cer"], "target_step": "brut"}, {"name": "v_redresse", "candidate_types": ["raw_text"], "metric_names": ["cer"], "target_step": "redresse"}]},
       "adapter_kwargs": {"tesseract:fra": {"label": "fra", "lang": "fra", "psm": 6}, "preprocess:deskew": {"label": "deskew", "operations": "deskew", "skew_amplitude_deg": 12.0}}}
for delay in (1.2, 1.8, 2.6):
    case = W / f"sigcli_{delay}"; shutil.rmtree(case, ignore_errors=True); case.mkdir()
    shutil.copytree(corpus, case / "corpus"); (case / "run.yaml").write_text(yaml.safe_dump(cfg))
    env = dict(os.environ, LOG=str(case / "l.log"))
    p = subprocess.Popen([PY, str(R / "c5c_cli_launch.py"), "run", str(case / "run.yaml"), "--resume-dir", str(case / "cache"), "--workers", "3", "-o", str(case / "r.html")], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(delay); t = time.time(); p.send_signal(signal.SIGINT)
    out, err = p.communicate(timeout=180)
    L = (case / "l.log").read_text().splitlines() if (case / "l.log").exists() else []
    after = [" ".join(l.split()[:3]) for l in L if l.startswith("BEGIN") and float(l.split()[-1]) > t + 0.01]
    recs = [json.loads(f.read_text()) for f in (case / "cache" / "records").glob("*.json")]
    print(f"délai {delay}: rc={p.returncode} BEGIN après signal={after} records={sorted((r['step_id'], r['outcome'], r.get('reason')) for r in recs)}")
    print("   stderr:", [l for l in err.strip().splitlines() if l][-2:])
    q = subprocess.run([PY, str(R / "c5c_cli_launch.py"), "run", str(case / "run.yaml"), "--resume-dir", str(case / "cache"), "--workers", "3", "-o", str(case / "r2.html")], env=dict(env, LOG=str(case / "l2.log")), capture_output=True, text=True)
    L2 = (case / "l2.log").read_text().splitlines() if (case / "l2.log").exists() else []
    okrec = {(r["step_id"], next(iter(r["artifacts"].values()))["document_id"]) for r in recs if r["outcome"] == "ok"}
    rerun = {tuple(l.split()[1:3]) for l in L2 if l.startswith("BEGIN")}
    print(f"   reprise rc={q.returncode} ; repayées={sorted(rerun & okrec)}")
