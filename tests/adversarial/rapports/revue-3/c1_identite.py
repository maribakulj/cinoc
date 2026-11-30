import json, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from harness import BRICK, corpus, launch
def scenario(title, brick_imports, expr, mutate, extra="", path_after=None, pre=None):
    base = Path(tempfile.mkdtemp(prefix="c1-")); pk = base / "pk"; pk.mkdir()
    (pk / "ce_b1.py").write_text(BRICK.format(name="ce_b1", imports=brick_imports, expr=expr, extra=extra))
    if pre: pre(base)
    docs = corpus(base / "corpus")
    cfg = {"path": [str(pk)], "bricks": [{"name": "ce_b1", "module": "ce_b1"}], "docs": docs,
           "steps": [{"id": "a", "adapter": "ce_b1"}], "cache": str(base / "cache")}
    r1 = launch(cfg)
    extra_path = mutate(base) or []
    r2 = launch({**cfg, "mode": "resume", "path": [*extra_path, str(pk)]})
    print(f"== {title}\n  run1 cer={r1.get('cer')} {r1.get('error') or r1.get('crash','')[-300:]}\n  resume reread={r2.get('reread')} cer={r2.get('cer')} {r2.get('error') or r2.get('crash','')[-500:]}")
    return base

# 1. homonyme d'un module stdlib, plus tôt dans sys.path
def homonym(base):
    h = base / "homonyme"; h.mkdir()
    (h / "colorsys.py").write_text("def rgb_to_hsv(r,g,b):\n    return ('HOMONYME',0,0)\n")
    return [str(h)]
scenario("homonyme stdlib (colorsys) devant sys.path", "", "str(__import__('colorsys').rgb_to_hsv(1,0,0)[0])", homonym)
scenario("homonyme stdlib, import statique paresseux", "", "(lambda: (__import__('importlib').import_module('colorsys')))().rgb_to_hsv(1,0,0)[0].__str__()", homonym)
# 2. module local non distribué importé statiquement, modifié
def local_helper_pre(base):
    (base / "pk" / "ce_helper.py").write_text("def f():\n    return 'abc'\n")
def local_helper_mut(base):
    (base / "pk" / "ce_helper.py").write_text("def f():\n    return 'xyz'\n")
scenario("module local non distribué (import statique) modifié", "import ce_helper", "ce_helper.f()", local_helper_mut, pre=local_helper_pre)
# 3. idem mais importé seulement paresseusement pour d1 (d0 ne l'importe jamais)
def lazy_pre(base):
    (base / "pk" / "ce_lazy.py").write_text("def f():\n    return 'abc'\n")
def lazy_mut(base):
    (base / "pk" / "ce_lazy.py").write_text("def f():\n    return 'xyz'\n")
scenario("module local paresseux importé pour d1 seulement", "", "(__import__('ce_lazy').f() if context.document_id=='d1' else 'abc')", lazy_mut, pre=lazy_pre)
