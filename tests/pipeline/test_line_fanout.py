"""Fan-out **par ligne** (QC segmentation, Q6, D-321) : reconnaître les lignes d'une
segmentation donnée **sans la toucher** — la chaîne « lignes figées » qui isole ce
que coûte une segmentation, à reconnaisseur constant.

Chaque ligne localisée est découpée et reconnue seule ; son texte est **regreffé**
dans la structure d'origine : mêmes régions, mêmes lignes, mêmes identifiants, même
géométrie, même ordre. Une ligne qu'on ne peut pas lire est **perdue déclarée** — son
texte d'origine n'est jamais gardé, ce serait le texte d'un autre moteur.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from cinoc.domain.artifacts import Artifact, ArtifactType, compute_content_hash
from cinoc.domain.errors import AdapterStepError, CinocError, EngineUnavailableError
from cinoc.domain.layout import (
    BBox,
    CanonicalLayout,
    Geometry,
    LayoutPage,
    Line,
    Region,
    Word,
)
from cinoc.domain.pipeline import PipelineStep
from cinoc.pipeline.line_fanout import execute_line_fanout
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import RunContext, StepOutput


class _Lecteur:
    """Reconnaisseur factice : lit dans ``textes`` le texte de la ligne reçue
    (``region_id`` de l'image), lève pour celles de ``echecs``."""

    name = "lecteur"
    version = "1.0"
    input_types = frozenset({ArtifactType.IMAGE})
    output_types = frozenset({ArtifactType.RAW_TEXT})

    def __init__(self, textes: dict[str, str], echecs: frozenset[str] = frozenset()):
        self.textes = textes
        self.echecs = echecs
        self.vus: list[str] = []

    def execute(
        self,
        inputs: dict[ArtifactType, Artifact],
        params: dict[str, Any],
        context: RunContext,
        control: RunControl,
    ) -> StepOutput:
        image = inputs[ArtifactType.IMAGE]
        ligne = str(image.region_id)
        self.vus.append(ligne)
        if ligne in self.echecs:
            raise AdapterStepError(f"illisible : {ligne}")
        out = Path(str(context.workspace_uri)) / f"{ligne}.txt"
        out.write_text(self.textes[ligne], encoding="utf-8")
        return StepOutput(
            artifacts={
                ArtifactType.RAW_TEXT: Artifact(
                    id=f"t:{ligne}",
                    document_id=context.document_id,
                    type=ArtifactType.RAW_TEXT,
                    uri=str(out),
                    content_hash=compute_content_hash(out.read_bytes()),
                )
            }
        )


def _box(x: int, y: int, w: int, h: int) -> Geometry:
    return Geometry(bbox=BBox(x=x, y=y, width=w, height=h))


def _source() -> CanonicalLayout:
    """Deux blocs, trois lignes localisées et une sans géométrie, texte Gallica et
    mots : tout ce que la regreffe doit garder ou retirer."""
    mot = Word(text="Gallica", geometry=_box(100, 100, 200, 40))
    return CanonicalLayout(
        pages=(
            LayoutPage(
                width=1000,
                height=2000,
                regions=(
                    Region(
                        id="TB1",
                        geometry=_box(90, 90, 820, 120),
                        lines=(
                            Line(
                                id="TL1",
                                text="Gallica 1",
                                geometry=_box(100, 100, 800, 40),
                                words=(mot,),
                            ),
                            Line(
                                id="TL2",
                                text="Gallica 2",
                                geometry=_box(100, 150, 800, 40),
                            ),
                        ),
                    ),
                    Region(
                        id="TB2",
                        geometry=_box(90, 290, 820, 60),
                        lines=(
                            Line(
                                id="TL3",
                                text="Gallica 3",
                                geometry=_box(100, 300, 800, 40),
                            ),
                            Line(id="TL4", text="sans géométrie"),
                        ),
                    ),
                ),
                reading_order=("TB2", "TB1"),
            ),
        )
    )


def _artefact(tmp_path: Path, layout: CanonicalLayout) -> Artifact:
    chemin = tmp_path / "source.layout.json"
    chemin.write_bytes(layout.model_dump_json().encode())
    return Artifact(
        id="l",
        document_id="d",
        type=ArtifactType.LAYOUT,
        uri=str(chemin),
        content_hash=compute_content_hash(chemin.read_bytes()),
    )


def _image(tmp_path: Path) -> Artifact:
    return Artifact(
        id="i",
        document_id="d",
        type=ArtifactType.IMAGE,
        uri=str(tmp_path / "page.png"),
        content_hash="0" * 64,
    )


def _run(
    tmp_path: Path,
    lecteur: _Lecteur,
    cropper: Any = None,
    layout: CanonicalLayout | None = None,
) -> tuple[StepOutput, CanonicalLayout]:
    context = RunContext(
        document_id="d", code_version="1", pipeline_name="p",
        workspace_uri=str(tmp_path),
    )  # fmt: skip
    sortie = execute_line_fanout(
        layout_artifact=_artefact(tmp_path, layout or _source()),
        page_image=_image(tmp_path),
        recognizer=lecteur,
        context=context,
        control=RunControl(),
        cropper=cropper,
    )
    rempli = CanonicalLayout.model_validate_json(
        Path(str(sortie.artifacts[ArtifactType.LAYOUT].uri)).read_bytes()
    )
    return sortie, rempli


_TEXTES = {"TB1.TL1": "un", "TB1.TL2": "deux", "TB2.TL3": "trois"}


def test_the_recognized_text_is_grafted_into_the_unchanged_structure(
    tmp_path: Path,
) -> None:
    source = _source()
    _, rempli = _run(tmp_path, _Lecteur(_TEXTES))
    (page,) = rempli.pages
    assert page.reading_order == source.pages[0].reading_order
    assert [r.id for r in page.regions] == ["TB1", "TB2"]
    for avant, apres in zip(source.pages[0].regions, page.regions, strict=True):
        assert avant.geometry == apres.geometry
        assert [line.id for line in apres.lines] == [line.id for line in avant.lines]
        assert [line.geometry for line in apres.lines] == [
            line.geometry for line in avant.lines
        ]
    textes = [line.text for r in page.regions for line in r.lines]
    assert textes == ["un", "deux", "trois", ""]
    # Les mots de la source parlaient du texte Gallica : ils ne valent plus rien.
    assert all(not line.words for r in page.regions for line in r.lines)


def test_a_line_without_geometry_is_lost_declared_never_invented(
    tmp_path: Path,
) -> None:
    lecteur = _Lecteur(_TEXTES)
    sortie, _ = _run(tmp_path, lecteur)
    assert "TB2.TL4" not in lecteur.vus
    assert sortie.partial is not None and "TL4" in sortie.partial


def test_a_failed_line_is_lost_and_the_others_are_read(tmp_path: Path) -> None:
    sortie, rempli = _run(tmp_path, _Lecteur(_TEXTES, frozenset({"TB1.TL2"})))
    textes = [line.text for r in rempli.pages[0].regions for line in r.lines]
    assert textes == ["un", "", "trois", ""]
    assert sortie.partial is not None and "2 ligne(s) perdue(s)" in sortie.partial


class _Absent(_Lecteur):
    """Un moteur qui ne peut tourner pour aucune ligne (binaire absent)."""

    def execute(self, inputs: Any, params: Any, context: Any, control: Any) -> Any:
        self.vus.append(str(inputs[ArtifactType.IMAGE].region_id))
        raise EngineUnavailableError("binaire absent")


def test_an_unavailable_engine_fails_the_step_at_the_first_line(
    tmp_path: Path,
) -> None:
    """Q11, D-333 : sur ArGiMi sans Tesseract, chaque ligne de chaque page était
    découpée puis perdue une à une — l'échec était connu dès la première."""
    lecteur = _Absent(_TEXTES)
    with pytest.raises(EngineUnavailableError):
        _run(tmp_path, lecteur)
    assert lecteur.vus == ["TB1.TL1"]


def test_a_complete_page_is_not_partial(tmp_path: Path) -> None:
    complet = _source().model_copy(deep=True)
    page = complet.pages[0]
    tb2 = page.regions[1].model_copy(update={"lines": page.regions[1].lines[:1]})
    complet = complet.model_copy(
        update={"pages": (page.model_copy(update={"regions": (page.regions[0], tb2)}),)}
    )
    sortie, _ = _run(tmp_path, _Lecteur(_TEXTES), layout=complet)
    assert sortie.partial is None


def test_a_multi_line_answer_stays_one_line(tmp_path: Path) -> None:
    """Un reconnaisseur qui rend « deux\\nlignes » pour une ligne : la ligne reste
    une ligne (le contrat est la ligne), ses parties jointes par une espace."""
    textes = {**_TEXTES, "TB1.TL1": "un\n  morceau \n"}
    _, rempli = _run(tmp_path, _Lecteur(textes))
    assert rempli.pages[0].regions[0].lines[0].text == "un morceau"


def test_each_line_is_cropped_by_its_own_relative_box(tmp_path: Path) -> None:
    boites: dict[str, tuple[float, float, float, float]] = {}

    def cropper(image: Artifact, rel: Any, line_id: str, context: Any) -> Artifact:
        boites[line_id] = rel
        return image.model_copy(update={"region_id": line_id})

    _run(tmp_path, _Lecteur(_TEXTES), cropper=cropper)
    assert boites["TB1.TL1"] == (0.1, 0.05, 0.9, 0.07)
    assert set(boites) == set(_TEXTES)


def test_the_output_is_deterministic(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    a, _ = _run(tmp_path / "a", _Lecteur(_TEXTES))
    b, _ = _run(tmp_path / "b", _Lecteur(_TEXTES))
    assert (
        a.artifacts[ArtifactType.LAYOUT].content_hash
        == b.artifacts[ArtifactType.LAYOUT].content_hash
    )


def test_a_multi_page_layout_is_refused(tmp_path: Path) -> None:
    source = _source()
    double = source.model_copy(update={"pages": source.pages * 2})
    with pytest.raises(AdapterStepError, match="une image par page"):
        _run(tmp_path, _Lecteur(_TEXTES), layout=double)


# --------------------------------------------------------------------------- #
# La déclaration : ``fanout_unit``
# --------------------------------------------------------------------------- #


def _etape(**champs: Any) -> PipelineStep:
    return PipelineStep(
        id="reco", kind="ocr", adapter_name="tesseract:fra",
        input_types=(ArtifactType.LAYOUT, ArtifactType.IMAGE),
        output_types=(ArtifactType.LAYOUT,), **champs,
    )  # fmt: skip


def test_a_line_fanout_is_declared_on_a_fanout_step() -> None:
    assert _etape(fanout=True, fanout_unit="line").fanout_unit == "line"
    with pytest.raises(CinocError, match="fanout_unit"):
        _etape(fanout_unit="line")


def test_the_default_unit_is_not_serialized() -> None:
    """Une étape par région sérialise exactement comme avant ``fanout_unit`` : son
    empreinte ne change pas, et les archives de campagne restent retrouvées."""
    region = _etape(fanout=True).model_dump(mode="json")
    assert "fanout_unit" not in region
    ligne = _etape(fanout=True, fanout_unit="line").model_dump(mode="json")
    assert ligne["fanout_unit"] == "line"
    assert json.loads(_etape(fanout=True).model_dump_json()) == region


def test_the_executor_runs_a_declared_line_fanout(tmp_path: Path) -> None:
    from cinoc.domain.pipeline import PipelineSpec
    from cinoc.pipeline.executor import PipelineExecutor

    spec = PipelineSpec(
        name="lignes_figees",
        initial_inputs=(ArtifactType.IMAGE, ArtifactType.LAYOUT),
        steps=(_etape(fanout=True, fanout_unit="line"),),
    )
    sorties = PipelineExecutor("test").execute_document(
        spec,
        {"tesseract:fra": _Lecteur(_TEXTES)},  # type: ignore[dict-item]
        {
            ArtifactType.IMAGE: _image(tmp_path),
            ArtifactType.LAYOUT: _artefact(tmp_path, _source()),
        },
        document_id="d",
        workspace_uri=str(tmp_path),
    )
    rempli = CanonicalLayout.model_validate_json(
        Path(str(sorties.artifacts[ArtifactType.LAYOUT].uri)).read_bytes()
    )
    textes = [line.text for r in rempli.pages[0].regions for line in r.lines]
    assert textes == ["un", "deux", "trois", ""]
    assert sorties.artifacts[ArtifactType.LAYOUT].produced_by_step == "reco"
