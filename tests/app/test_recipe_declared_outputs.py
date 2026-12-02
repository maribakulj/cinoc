"""Une étape de recette déclare ce que son réglage la fait produire.

``ocr_simple`` avec ``ocr.alto=true`` : Tesseract publie un ``ALTO_XML`` en plus de
son texte. Le rôle ``ocr`` ne promet que ``RAW_TEXT`` ; sans que le planificateur
déclare l'ALTO sur l'étape, « produit ⊆ déclaré » la mettait en échec
(``undeclared_output_type``) et le bilan du run plantait sur son libellé. Le
binaire est remplacé par un faux ; le reste du chemin (planificateur, exécuteur,
rapport) est le vrai.
"""

from __future__ import annotations

from pathlib import Path
from typing import get_args

import pytest

from cinoc.app import run
from cinoc.app.modules.registry import ModuleRegistry, register_default_modules
from cinoc.app.recipe_queue import RecipeEntry, plan_recipe_run
from cinoc.domain.artifacts import ArtifactType
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.usage import FailureReason
from cinoc.reports.renderer import default_report_renderer
from cinoc.reports.sections.overview import REASON_LABELS

_TSV = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num"
    "\tleft\ttop\twidth\theight\tconf\ttext\n"
    "5\t1\t1\t1\t1\t1\t0\t0\t5\t5\t93\tmot\n"
)
_ALTO = b'<alto xmlns="http://www.loc.gov/standards/alto/ns-v4#"><Layout/></alto>'


def _corpus(folder: Path) -> CorpusSpec:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "d.png").write_bytes(b"\x89PNG stub")
    (folder / "d.gt.txt").write_text("mot", encoding="utf-8")
    return CorpusSpec(
        name="c",
        documents=(
            DocumentRef(
                id="d",
                image_uri=str(folder / "d.png"),
                ground_truths=(
                    GroundTruthRef(
                        type=ArtifactType.RAW_TEXT, uri=str(folder / "d.gt.txt")
                    ),
                ),
            ),
        ),
    )


@pytest.fixture
def fake_tesseract(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(**kwargs: object) -> dict[str, bytes]:
        produced = {"txt": b"mot", "tsv": _TSV.encode()}
        renderers = kwargs["renderers"]
        assert isinstance(renderers, tuple)
        if "alto" in renderers:
            produced["alto"] = _ALTO
        return produced

    monkeypatch.setattr("cinoc.adapters.ocr.tesseract.run_tesseract", fake)


@pytest.mark.parametrize("alto", [False, True])
def test_ocr_simple_declares_the_alto_its_setting_makes_it_produce(
    tmp_path: Path, fake_tesseract: None, alto: bool
) -> None:
    spec = plan_recipe_run(
        _corpus(tmp_path / "corpus"),
        (
            RecipeEntry(
                recipe="ocr_simple",
                choices={"ocr": "tesseract"},
                params={"ocr": {"lang": "eng", "alto": alto}},
            ),
        ),
        run_id="alto",
    )
    (step,) = spec.pipelines[0].steps
    assert (ArtifactType.ALTO_XML in step.output_types) is alto
    registry = ModuleRegistry()
    register_default_modules(registry)

    result = run(spec, registry=registry, code_version="t", max_workers=1)

    (unit,) = result.usage
    assert (unit.outcome, unit.reason) == ("ok", None)
    html = default_report_renderer().render(result, title="t")
    assert "Unités en échec" not in html


@pytest.mark.parametrize("layout", [False, True])
def test_ocr_simple_declares_the_layout_its_mistral_setting_asks_for(
    tmp_path: Path, layout: bool
) -> None:
    """Un type de sortie est fonction du réglage, jamais de la réponse (D-313)."""
    spec = plan_recipe_run(
        _corpus(tmp_path / "corpus"),
        (
            RecipeEntry(
                recipe="ocr_simple",
                choices={"ocr": "mistral_ocr"},
                params={"ocr": {"layout": layout}},
            ),
        ),
        run_id="layout",
    )
    (step,) = spec.pipelines[0].steps
    assert (ArtifactType.LAYOUT in step.output_types) is layout


def test_every_failure_reason_has_a_label_in_both_languages() -> None:
    """Le bilan d'un run et le rapport lisent ``REASON_LABELS[motif]`` : un motif
    sans libellé plante au moment de dire pourquoi une unité a échoué."""
    assert set(REASON_LABELS) == set(get_args(FailureReason))
    assert all(fr and en for fr, en in REASON_LABELS.values())
