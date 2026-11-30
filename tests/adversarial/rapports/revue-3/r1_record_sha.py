"""Recalcul indépendant de record_sha256 depuis le fichier du record (puce du 30/11)."""
import hashlib, json, tempfile
from pathlib import Path
from tests.adversarial.identite._identite import monter_campagne
from cinoc.domain.usage import ResourceUsage
c = monter_campagne(Path(tempfile.mkdtemp(prefix="r1s-")) / "c", usage=ResourceUsage(tokens_in=3, duration_seconds=1.5))
KEEP = ["step_id", "lookup_key", "definition", "outcome", "reason", "step_issues", "missing_outputs", "line_outcomes", "served_models"]
mine = {}
for f in (c.cache / "records").glob("*.json"):
    raw = json.loads(f.read_bytes())
    content = {k: raw[k] for k in KEEP if k in raw}
    missing = [k for k in KEEP if k not in raw]
    content["usage"] = {k: v for k, v in raw["usage"].items() if k != "duration_seconds"}
    content["artifacts"] = sorted([k, a["content_hash"]] for k, a in raw["artifacts"].items())
    mine[raw["lookup_key"]] = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    extra = sorted(set(raw) - set(KEEP) - {"usage", "artifacts"})
pub = {s.lookup_key: s.record_sha256 for l in c.resultat.usage for s in l.steps}
print("champs du record hors forme canonique:", extra, "| manquants:", missing)
print("recalcul indépendant == publié:", mine == pub, len(pub))
