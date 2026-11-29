"""H2 — variance : deux runs de politiques différentes → deux fourchettes nommées."""
import sys, io, contextlib, tempfile
from pathlib import Path
from cinoc.app.results import load_run_result
from cinoc.app.variance import summarize_runs
from cinoc.interfaces._correction_command import write_variance
rs = [load_run_result(f) for f in sys.argv[1:]]
v = summarize_runs(rs)
for s in v.spreads:
    if s.metric == "cer" and s.pipeline == "A":
        print(s.pipeline, s.view, s.metric, s.failure_policy, s.principal_quality, s.n, s.minimum, s.maximum)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    write_variance(Path(tempfile.mkdtemp()) / "r.html", v)
print([l for l in buf.getvalue().splitlines() if " A " in l and "cer" in l])
