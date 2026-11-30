import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from harness import BRICK, corpus, launch
base = Path(tempfile.mkdtemp(prefix="c2-")); pk = base / "pk"; pk.mkdir()
(pk / "ce_b1.py").write_text(BRICK.format(name="ce_b1", imports="", expr="str(__import__('colorsys').rgb_to_hsv(1,0,0)[0])", extra=""))
h = base / "h"; h.mkdir(); (h / "colorsys.py").write_text("def rgb_to_hsv(r,g,b):\n    return ('HOMONYME',0,0)\n")
docs = corpus(base / "corpus")
cfg = {"path": [str(pk)], "bricks": [{"name": "ce_b1", "module": "ce_b1"}], "docs": docs, "steps": [{"id": "a", "adapter": "ce_b1"}], "cache": str(base / "cache")}
print("fresh sans homonyme", launch(cfg)["cer"])
print("fresh avec homonyme", launch({**cfg, "cache": str(base/"c2"), "path": [str(h), str(pk)]})["cer"])
print("resume avec homonyme sur cache sans", launch({**cfg, "mode": "resume", "path": [str(h), str(pk)]}))
