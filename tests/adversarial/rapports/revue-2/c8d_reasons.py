"""B1 : chaque FailureReason a un libellé FR/EN (rapport et résumé CLI)."""
import typing
from cinoc.domain.usage import FailureReason
from cinoc.reports.sections.overview import REASON_LABELS
print("motifs sans libellé :", sorted(set(typing.get_args(FailureReason)) - set(REASON_LABELS)))
