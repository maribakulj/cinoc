import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from harness import BRICK, corpus, launch
for layout in ("ns/ns", "reg/ns"):
    base = Path(tempfile.mkdtemp(prefix="c4b-")); pk = base / "pk"; pk.mkdir()
    (pk / "ce_b1.py").write_text(BRICK.format(name="ce_b1", imports="", expr="'abc'", extra=""))
    root = base / "ns"; d = root / "ns_a" / "sub"; d.mkdir(parents=True)
    if layout.startswith("reg"): (root / "ns_a" / "__init__.py").write_text("raise SystemExit('effet de bord du parent')\n" if False else "")
    (d / "m.py").write_text("X = 1\n")
    docs = corpus(base / "corpus")
    cfg = {"path": [str(pk), str(root)], "bricks": [{"name": "ce_b1", "module": "ce_b1"}], "docs": docs, "steps": [{"id": "a", "adapter": "ce_b1"}], "cache": str(base / "cache")}
    launch({**cfg, "preload": ["ns_a.sub.m"]})
    r = launch({**cfg, "mode": "resume"}); print(layout, "sans modif:", r.get("reread") or r)
    (d / "m.py").write_text("X = 2\n")
    r = launch({**cfg, "mode": "resume"}); print(layout, "m.py modifié:", r.get("reread") or r)
    # parent with side effect must not be executed during validation
    if layout.startswith("reg"):
        (root / "ns_a" / "__init__.py").write_text("import os\nopen(os.environ['MARK'],'a').write('x')\n")
        mark = base / "mark"; import os
        r = launch({**cfg, "mode": "resume"}, env={"MARK": str(mark)}); print(layout, "__init__ du parent exécuté pendant la validation ?", mark.exists(), r.get("reread"))
