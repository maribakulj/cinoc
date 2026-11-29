"""Archive S30 (format 3) passée en --resume-dir : refusée, rien écrit.
Aussi : CLI réelle (`cinoc run --resume-dir <archive>` et `--offline`)."""
import hashlib, subprocess, sys, yaml, tempfile, shutil
from pathlib import Path
def snap(d):
    return {str(p.relative_to(d)): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "d") for p in sorted(d.rglob("*"))} | {".": d.stat().st_mtime_ns}
from cinoc.app.resume import ResumeStore, CacheFormatError
for arch in sys.argv[1:]:
    d = Path(arch); before = snap(d)
    try:
        ResumeStore(d); print(d.name, "OUVERT ?!")
    except CacheFormatError as e:
        print(d.name, "refusé :", str(e).split(" : ", 1)[1][:150])
    print("   inchangé (ResumeStore) :", snap(d) == before)
    # CLI
    tmp = Path(tempfile.mkdtemp()); (tmp / "p.png").write_bytes(b"\x89PNG x"); (tmp / "p.gt.txt").write_text("x")
    cfg = {"corpus": {"name": "c", "documents": [{"id": "p", "image_uri": "p.png", "ground_truths": [{"type": "raw_text", "uri": "p.gt.txt"}]}]},
           "pipelines": [{"name": "t", "initial_inputs": ["image"], "steps": [{"id": "ocr", "kind": "ocr", "adapter_name": "tesseract:fra", "input_types": ["image"], "output_types": ["raw_text"]}]}],
           "evaluation": {"views": [{"name": "v", "candidate_types": ["raw_text"], "metric_names": ["cer"]}]},
           "adapter_kwargs": {"tesseract:fra": {"label": "fra", "lang": "fra"}}}
    (tmp / "run.yaml").write_text(yaml.safe_dump(cfg))
    for extra in ([], ["--offline"]):
        p = subprocess.run([sys.executable, "-c", "import sys; from cinoc.interfaces.cli import main; sys.exit(main())", "run", str(tmp / "run.yaml"), "--resume-dir", str(d), "-o", str(tmp / "r.html"), *extra], capture_output=True, text=True, cwd=tmp)
        print(f"   CLI {extra or ['resume']}: rc={p.returncode} {(p.stderr.strip().splitlines() or [''])[-1][:160]!r} ; inchangé={snap(d) == before}")
