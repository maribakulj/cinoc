import sys
from cinoc.app.results import load_run_result
from cinoc.reports.renderer import default_report_renderer
r = load_run_result(sys.argv[1])
html = default_report_renderer().render(r, lang=sys.argv[3] if len(sys.argv) > 3 else "fr")
open(sys.argv[2], "w", encoding="utf-8").write(html)
