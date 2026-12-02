"""Section comparaison appariée : ``macro_documents`` ``None`` (métrique sans
macro, support non défini) n'est pas ``()`` (D^M défini mais vide)."""

from __future__ import annotations

import pytest

from cinoc.evaluation.comparison import (
    ComparisonPayload,
    GlobalSupport,
    PairSupport,
)
from cinoc.reports.sections.paired_comparison import _comparison_block


def _payload(macro_documents: tuple[str, ...] | None) -> ComparisonPayload:
    return ComparisonPayload(
        metric="air",
        pairs=(
            PairSupport(
                a="A",
                b="B",
                micro_documents=("d0",),
                macro_documents=macro_documents,
                micro={"A": 0.1, "B": 0.2},
                macro={"A": None, "B": None},
            ),
        ),
        global_support=GlobalSupport(
            micro_documents=("d0",),
            macro_documents=macro_documents,
            micro={"A": 0.1, "B": 0.2},
            macro={"A": None, "B": None},
            document_macro={"A": None, "B": None},
            ranking=("A", "B"),
        ),
    )


def test_a_metric_without_macro_prints_no_macro_size() -> None:
    html = _comparison_block(_payload(None), {}, "fr")
    assert "pas de macro pour cette métrique" in html
    assert '<span class="muted">(' not in html


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_an_empty_defined_macro_support_prints_its_size(lang: str) -> None:
    html = _comparison_block(_payload(()), {}, lang)
    assert '<span class="muted">(0)</span>' in html
    assert "pas de macro" not in html and "no macro" not in html
