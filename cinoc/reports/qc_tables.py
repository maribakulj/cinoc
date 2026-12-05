"""Les tableaux du contrôle de segmentation (QC segmentation Q8b, D-328) — couche 7,
lecture pure du ``RunResult``, zéro recalcul.

Deux tableaux CSV, à clés stables (``document_id`` : l'identifiant du corpus, ark et
folio d'une page Gallica ; ``page`` : le rang de la page dans le document ;
``region_id`` : l'id déclaré par la VT) :

- ``regions`` : une ligne par (vue, pipeline, document, page, région de la VT), de
  l'analyse ``region_attribution`` — texte et erreurs de segmentation ;
- ``pages`` : une ligne par page triée, de l'analyse ``segmentation_triage`` — coût,
  bornes, étiquette, et la règle qui l'a donnée.

Strate et grappe de chaque document viennent des résultats par document. Un tableau
dont l'analyse est absente n'est pas produit. Les taux sont en fraction, comme dans
le ``RunResult`` ; une valeur absente est une cellule vide.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence

from cinoc.evaluation.qc_payloads import (
    RegionAttributionPayload,
    SegmentationTriagePayload,
)
from cinoc.evaluation.result import RunResult

_REGIONS = (
    "view", "pipeline", "document_id", "stratum", "cluster", "page", "region_id",
    "region_type", "chars", "errors", "lines", "missed", "split", "merged",
    "crossing",
)  # fmt: skip
_PAGES = (
    "view", "document_id", "stratum", "cluster", "label", "reference_length",
    "rate_kept", "rate_ideal", "rate_resegmented", "cost", "low", "high", "gain",
    "kept", "ideal", "resegmented", "metric", "threshold", "confidence",
)  # fmt: skip


def _cell(value: object) -> object:
    return "" if value is None else value


def _csv(header: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows([_cell(v) for v in row] for row in rows)
    return out.getvalue()


def segmentation_tables(result: RunResult) -> dict[str, str]:
    """``{"regions": csv, "pages": csv}``, chacun seulement si son analyse est là."""
    identity = {d.document_id: (d.stratum, d.cluster) for d in result.documents}
    regions: list[tuple[object, ...]] = []
    pages: list[tuple[object, ...]] = []
    for analysis in result.analyses:
        payload = analysis.payload
        if isinstance(payload, RegionAttributionPayload):
            for r in payload.rows:
                stratum, cluster = identity.get(r.document_id, (None, None))
                regions.append((
                    analysis.view, r.pipeline, r.document_id, stratum, cluster,
                    r.page, r.region_id, r.region_type, r.chars, r.errors, r.lines,
                    r.missed, r.split, r.merged, r.crossing,
                ))  # fmt: skip
        elif isinstance(payload, SegmentationTriagePayload):
            rule = (
                payload.kept, payload.ideal, payload.resegmented, payload.metric,
                payload.threshold, payload.confidence,
            )  # fmt: skip
            for p in payload.pages:
                pages.append((
                    analysis.view, p.document_id, p.stratum, p.cluster, p.label,
                    p.reference_length, p.rate_kept, p.rate_ideal,
                    p.rate_resegmented, p.cost, p.low, p.high, p.gain, *rule,
                ))  # fmt: skip
    tables: dict[str, str] = {}
    if regions:
        tables["regions"] = _csv(_REGIONS, regions)
    if pages:
        tables["pages"] = _csv(_PAGES, pages)
    return tables


__all__ = ["segmentation_tables"]
