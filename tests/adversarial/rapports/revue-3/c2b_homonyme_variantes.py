import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from harness import BRICK, corpus, launch
def case(title, imports, expr, homonym_at_record, homonym_at_resume, extra=""):
    base = Path(tempfile.mkdtemp(prefix="c2b-")); pk = base / "pk"; pk.mkdir()
    (pk / "ce_b1.py").write_text(BRICK.format(name="ce_b1", imports=imports, expr=expr, extra=extra))
    h = base / "h"; h.mkdir(); (h / "colorsys.py").write_text("def rgb_to_hsv(r,g,b):\n    return ('HOMONYME',0,0)\n")
    docs = corpus(base / "corpus")
    cfg = {"bricks": [{"name": "ce_b1", "module": "ce_b1"}], "docs": docs, "steps": [{"id": "a", "adapter": "ce_b1"}], "cache": str(base / "cache")}
    p1 = [str(h), str(pk)] if homonym_at_record else [str(pk)]
    p2 = [str(h), str(pk)] if homonym_at_resume else [str(pk)]
    r1 = launch({**cfg, "path": p1}); r2 = launch({**cfg, "path": p2, "mode": "resume"})
    print(f"{title}: fresh cer={r1.get('cer')} | resume reread={r2.get('reread') or r2.get('error') or r2.get('crash','')[-200:]} cer={r2.get('cer')}")
dyn = "str(__import__('colorsys').rgb_to_hsv(1,0,0)[0])"
case("dynamique non déclaré, homonyme apparu après", "", dyn, False, True)
case("dynamique non déclaré, homonyme retiré après", "", dyn, True, False)
case("import statique, homonyme apparu après", "import colorsys", "str(colorsys.rgb_to_hsv(1,0,0)[0])", False, True)
case("import statique, homonyme retiré après", "import colorsys", "str(colorsys.rgb_to_hsv(1,0,0)[0])", True, False)
case("dynamic_modules déclaré, homonyme apparu après", "", dyn, False, True, extra='dynamic_modules = ("colorsys",)')
