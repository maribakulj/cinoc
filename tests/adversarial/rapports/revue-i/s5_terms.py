"""S5 : table de non-estimabilité, métrique par métrique (terms, macro)."""
import inspect
from cinoc.evaluation.registry import MetricRegistry, register_default_metrics
reg = MetricRegistry(); register_default_metrics(reg)
for name in sorted(reg.names()):
    m = reg.document_metric(name)
    if m is None:
        continue
    t = None if m.terms is None else m.terms.__name__
    ret = inspect.signature(m.statistic).return_annotation if hasattr(m, "statistic") else "?"
    print(f"{name:32s} terms={str(t):18s} macro={m.macro!s:5s} cat={m.spec.category.value:12s} fin={m.finalize.__name__}")
