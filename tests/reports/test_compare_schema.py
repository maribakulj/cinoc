"""Le widget « comparer un run » refuse un autre schéma que celui du code.

``RunResult`` écrit sa version en **un** point, ``SCHEMA_VERSION`` ; le widget
(``compare.js``), qui est un fichier statique, la répète : ce garde-fou les tient
égales.
"""

from __future__ import annotations

import re

from cinoc.evaluation.result import SCHEMA_VERSION
from cinoc.reports.embedded import asset_text


def test_compare_js_attend_la_version_du_schema() -> None:
    trouve = re.search(r"var SCHEMA = (\d+);", asset_text("compare.js"))
    assert trouve is not None, "compare.js ne déclare plus `var SCHEMA = N;`"
    assert int(trouve.group(1)) == SCHEMA_VERSION
