import json, os, subprocess, sys, tempfile, shutil
from pathlib import Path
SP = Path(__file__).resolve().parent
PY = str(SP.parent / "venv" / "bin" / "python")
WT = str(SP.parent / "wt")
BRICK = '''
import json, os
from pathlib import Path
from cinoc.domain.artifacts import Artifact, ArtifactType, compute_content_hash
from cinoc.pipeline.types import StepOutput
from cinoc.adapters._workspace import workspace_artifact_path
{imports}
class B:
    name = "{name}"
    version = "1.0"
    {extra}
    input_types = frozenset({{ArtifactType.IMAGE}})
    output_types = frozenset({{ArtifactType.RAW_TEXT}})
    def execute(self, inputs, params, context, control):
        text = {expr}
        p = workspace_artifact_path(context.workspace_uri, context.document_id, self.name, "txt")
        b = text.encode(); p.write_bytes(b)
        log = os.environ.get("CE_LOG")
        if log:
            with open(log, "a") as f: f.write(context.document_id + "\\n")
        return StepOutput(artifacts={{ArtifactType.RAW_TEXT: Artifact(id=context.document_id + ":" + self.name, document_id=context.document_id, type=ArtifactType.RAW_TEXT, uri=str(p), content_hash=compute_content_hash(b))}})
def build(kw):
    return B()
'''
def corpus(root, n=2):
    root.mkdir(parents=True, exist_ok=True); docs = []
    for i in range(n):
        img = root / f"d{i}.png"; img.write_bytes(b"\x89PNG fake %d" % i)
        gt = root / f"d{i}.txt"; gt.write_text("abc")
        docs.append({"id": f"d{i}", "image": str(img), "gt": str(gt)})
    return docs
def launch(cfg, env=None, cwd=None):
    f = Path(tempfile.mktemp(suffix=".json")); f.write_text(json.dumps(cfg))
    e = {**os.environ, **(env or {})}
    p = subprocess.run([PY, "-P", str(SP / "pilot.py"), str(f)], capture_output=True, text=True, env=e, cwd=cwd or "/")
    for line in p.stdout.splitlines():
        if line.startswith("@@"): return json.loads(line[2:])
    return {"crash": p.stderr[-2000:]}
