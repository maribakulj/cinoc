import sys, tempfile, cProfile, pstats
from pathlib import Path
sys.argv = [sys.argv[0], sys.argv[1]]; sys.path.insert(0, "/tmp/claude-0/-home-user-cinoc/ba51ebd3-028f-5e81-8193-80881c86be9f/scratchpad")
from perf_t2 import build, Fake, ModuleRegistry, register_default_modules, ResumeStore, run, T
def one():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t); spec = build(tmp, 10); reg = ModuleRegistry(); register_default_modules(reg)
        reg.register_builder("fka", lambda kw: Fake("fka:x", T.IMAGE, T.RAW_TEXT)); reg.register_builder("fkb", lambda kw: Fake("fkb:x", T.RAW_TEXT, T.CORRECTED_TEXT))
        run(spec, registry=reg, code_version="p", max_workers=1, resume_store=ResumeStore(tmp / "cache"), mode="fresh")
one(); one()
pr = cProfile.Profile(); pr.enable(); one(); pr.disable()
st = pstats.Stats(pr); st.sort_stats("cumulative").print_stats(r"cinoc/(evaluation/(protocol|distributions)|app/(run_environment|orchestrator|archive)|pipeline/(closure|environment))", 18)
