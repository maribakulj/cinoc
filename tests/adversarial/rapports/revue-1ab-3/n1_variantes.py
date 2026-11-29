"""N1 — variantes : clé output_types absente ; seconde étape muette d'un pipeline
multi-étapes ; dépôt web de la même ; recette web (rôles internes) ; type d'erreur."""
import io, zipfile, yaml, tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from cinoc.app import load_run_spec
from cinoc.app.recipes import roles
from cinoc.interfaces.web.app import create_app
from cinoc.interfaces.web.security.csrf import CSRF_HEADER
from cinoc.interfaces import cli
def spec(): return {
 "pipelines": [
  {"name": "ok", "initial_inputs": ["image"], "steps": [{"id": "o1", "kind": "ocr", "adapter_name": "precomputed:ocr", "input_types": ["image"], "output_types": ["raw_text"]}]},
  {"name": "deux", "initial_inputs": ["image"], "steps": [
    {"id": "s1", "kind": "ocr", "adapter_name": "precomputed:ocr", "input_types": ["image"], "output_types": ["raw_text"]},
    {"id": "muette2", "kind": "correction", "adapter_name": "precomputed:ocr", "input_types": ["raw_text"]}]}],
 "evaluation": {"views": [{"name": "texte", "candidate_types": ["raw_text"], "metric_names": ["cer"]}]},
 "adapter_kwargs": {"precomputed:ocr": {"source_label": "ocr"}}}
with tempfile.TemporaryDirectory() as t:
    t = Path(t); (t/"d1.png").write_bytes(b"\x89PNG"); (t/"d1.gt.txt").write_text("a"); (t/"d1.ocr.txt").write_text("a")
    cfg = {"corpus": {"name": "c", "documents": [{"id": "d1", "image_uri": "d1.png", "ground_truths": [{"type": "raw_text", "uri": "d1.gt.txt"}]}]}, **spec()}
    (t/"c.yaml").write_text(yaml.safe_dump(cfg))
    try: load_run_spec(t/"c.yaml"); print("YAML clé absente : ACCEPTÉ")
    except Exception as e: print("YAML clé absente :", type(e).__name__, "|", e)
    print("CLI --check code", cli.main(["run", str(t/"c.yaml"), "--check"]))
    client = TestClient(create_app(reports_dir=t/"rep", rate_limit=1000))
    a = io.BytesIO()
    with zipfile.ZipFile(a, "w") as z:
        z.writestr("p1.png", b"\x89PNG\r\n\x1a\n" + b"0"*32); z.writestr("p1.gt.txt", "a"); z.writestr("p1.ocr.txt", "a")
    cid = client.post("/api/corpus", files={"file": ("c.zip", a.getvalue(), "application/zip")}, headers={CSRF_HEADER: "1"}).json()["corpus_id"]
    r = client.post("/api/runs/spec", headers={CSRF_HEADER: "1"}, json={"corpus_id": cid, "spec": yaml.safe_dump(spec())})
    print("web dépôt :", r.status_code, r.text[:300])
print("rôles de recette à sorties vides :", [k for k, r in roles().items() if not r.sorties])
