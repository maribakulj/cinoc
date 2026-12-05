"""Passage à l'échelle du contrôle de segmentation (QC segmentation Q10, D-331).

Cibles **mesurées** sur la VM (1 000 pages synthétiques, un processus : 0,11 s et
28 Ko de ``RunResult`` par page, rapport 5,6 Ko par page, 482 Mo de mémoire au
plus) puis verrouillées avec une marge :

- toujours (40 pages) : les **tailles** par page — déterministes ;
- avec ``CINOC_SCALE_PAGES=5000`` (marqueur ``slow``, hors CI) : aussi le **temps**
  et la **mémoire**, qui dépendent de la machine.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from cinoc.evaluation.overlays import OVERLAY_PAGES
from cinoc.evaluation.qc_payloads import (
    RegionAttributionPayload,
    SegmentationOverlaysPayload,
    SegmentationTriagePayload,
)
from cinoc.reports.qc_tables import segmentation_tables
from cinoc.reports.renderer import EMBEDDED_EXPORT_MAX, default_report_renderer
from tests.scale._qc_synth import qc_run

#: Octets par page au plus : ``RunResult`` (JSON), rapport (HTML). Le rapport a en
#: plus une part fixe : 1 Mo, et les deux exports embarqués tant qu'ils tiennent
#: dans leur budget (base64 : 4/3 de leur taille).
RESULT_BYTES_PER_PAGE = 35_000
REPORT_BYTES_PER_PAGE = 8_000
REPORT_FIXED_BYTES = 1_000_000 + 2 * EMBEDDED_EXPORT_MAX * 4 // 3
#: Secondes par page et mémoire au plus (machine de référence : la VM, 8 cœurs).
SECONDS_PER_PAGE = 0.25
RSS_BYTES_PER_PAGE = 800_000
RSS_FIXED_BYTES = 300_000_000


def _check_sizes(pages: int, tmp_path: Path) -> float:
    started = time.perf_counter()
    result = qc_run(pages, tmp_path)
    elapsed = time.perf_counter() - started
    kinds = {type(a.payload) for a in result.analyses}
    assert {RegionAttributionPayload, SegmentationTriagePayload} <= kinds
    (overlays,) = [
        a.payload for a in result.analyses
        if isinstance(a.payload, SegmentationOverlaysPayload)
    ]  # fmt: skip
    assert len(overlays.pages) == min(OVERLAY_PAGES, pages)
    assert len(result.model_dump_json()) <= RESULT_BYTES_PER_PAGE * pages
    html = default_report_renderer().render(result)
    assert len(html.encode()) <= REPORT_FIXED_BYTES + REPORT_BYTES_PER_PAGE * pages
    tables = segmentation_tables(result)
    # Une ligne par (pipeline, page, région) ; une par page triée (en-têtes compris).
    assert tables["regions"].count("\n") == 1 + 3 * 2 * pages
    assert tables["pages"].count("\n") == 1 + pages
    return elapsed


def test_sizes_grow_linearly_within_budget(tmp_path: Path) -> None:
    _check_sizes(40, tmp_path)


@pytest.mark.slow
@pytest.mark.skipif(
    not os.environ.get("CINOC_SCALE_PAGES"),
    reason="CINOC_SCALE_PAGES=5000 pour la mesure d'échelle (hors CI)",
)
def test_a_campaign_of_thousands_of_pages_holds_its_targets(tmp_path: Path) -> None:
    pages = int(os.environ["CINOC_SCALE_PAGES"])
    elapsed = _check_sizes(pages, tmp_path)
    assert elapsed <= SECONDS_PER_PAGE * pages
    resource = pytest.importorskip("resource")  # POSIX seulement
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    assert rss <= RSS_FIXED_BYTES + RSS_BYTES_PER_PAGE * pages
