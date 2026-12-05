"""La campagne de contrôle de segmentation : cinq chaînes, un seul reconnaisseur
(QC segmentation Q7, D-323).

Tout l'écart CER(GG) − CER(VV) tient à ce que R soit **le même** des deux côtés :
une file où il diffère est refusée, et un reconnaisseur de bloc prend sa forme
ligne là où la chaîne lit des lignes.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.app.modules import ModuleRegistry, register_default_modules
from cinoc.app.modules.registry import check_spec_settings
from cinoc.app.qc_recipe import (
    QC_CHAINS,
    plan_qc_segmentation,
    qc_segmentation_entries,
)
from cinoc.app.recipes import RecipeError, load_recipes
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef
from cinoc.domain.run_spec import RunSpec

_CORPUS = CorpusSpec(
    name="c", documents=(DocumentRef(id="d", image_uri="d.png", ground_truths=()),)
)


def _plan(*, bricks: tuple[str, ...] = (), settings: tuple[str, ...] = ()) -> RunSpec:
    entries = qc_segmentation_entries(bricks=bricks, settings=settings)
    return plan_qc_segmentation(_CORPUS, entries, run_id="r")


def _by_chain(spec: RunSpec) -> dict[str, object]:
    recipes = {recipe: chain for chain, recipe in QC_CHAINS.items()}
    return {recipes[p.name.split(" ", 1)[0]]: p for p in spec.pipelines}


def _reco(spec: RunSpec, chain: str) -> tuple[str, dict[str, object]]:
    pipeline = _by_chain(spec)[chain]
    step = pipeline.step_by_id("reco")  # type: ignore[attr-defined]
    return step.adapter_name, dict(spec.adapter_kwargs[step.adapter_name])


def test_the_campaign_has_the_five_chains_of_the_plan() -> None:
    spec = _plan()
    chains = _by_chain(spec)
    assert list(chains) == ["G0", "GG", "GN", "NN", "VV"]
    kinds = {
        chain: [
            (s.adapter_name.split(":", 1)[0], s.fanout_unit if s.fanout else None)
            for s in p.steps  # type: ignore[attr-defined]
        ]
        for chain, p in chains.items()
    }
    assert kinds["G0"] == [("alto_source", None)]
    assert kinds["GG"] == [("alto_source", None), ("tesseract", "line")]
    assert kinds["GN"] == [("alto_source", None), ("tesseract_layout", "region")]
    assert kinds["NN"] == [("tesseract_layout", None), ("tesseract_layout", "region")]
    assert kinds["VV"] == [("truth_layout", None), ("tesseract", "line")]


def test_the_shipped_campaign_builds_with_the_registry() -> None:
    registry = ModuleRegistry()
    register_default_modules(registry)
    check_spec_settings(_plan(), registry)


def test_a_block_recognizer_reads_lines_in_its_line_form() -> None:
    """``tesseract_layout`` refait les lignes d'un bloc ; une ligne, il la lit en
    ``tesseract`` ``psm`` 7 — même moteur, mêmes réglages."""
    spec = _plan(settings=("reco.lang=fra",))
    gn_name, gn = _reco(spec, "GN")
    gg_name, gg = _reco(spec, "GG")
    assert gn_name.startswith("tesseract_layout") and "psm" not in gn
    assert gg_name.startswith("tesseract:") and gg["psm"] == 7
    assert gn["lang"] == gg["lang"] == "fra"
    assert _reco(spec, "VV") == (gg_name, gg)


def test_a_chosen_recognizer_is_the_same_everywhere() -> None:
    spec = _plan(bricks=("reco=kraken",), settings=("reco.model=m.mlmodel",))
    readers = {chain: _reco(spec, chain) for chain in ("GG", "GN", "NN", "VV")}
    assert {name.split(":", 1)[0] for name, _ in readers.values()} == {"kraken"}
    assert {settings["model"] for _, settings in readers.values()} == {"m.mlmodel"}


def test_the_segmenter_is_chosen_for_the_resegmented_chain_only() -> None:
    spec = _plan(bricks=("seg=doclayout_yolo",))
    nn = _by_chain(spec)["NN"]
    assert nn.steps[0].adapter_name.startswith("doclayout_yolo")  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("bricks", "settings"),
    [
        ((), ("3:reco.lang=deu",)),  # GN lit en allemand, les autres non
        (("2:reco=kraken",), ()),  # GG lu par un autre moteur
        ((), ("3:reco.psm=4",)),  # GN découpe autrement que NN
    ],
)
def test_a_recognizer_that_differs_between_chains_is_refused(
    bricks: tuple[str, ...], settings: tuple[str, ...]
) -> None:
    with pytest.raises(RecipeError, match="reconnaisseur diffère"):
        _plan(bricks=bricks, settings=settings)


def test_the_chains_stay_out_of_the_page_catalogue() -> None:
    """Elles supposent le corpus de campagne : la page ne les propose pas."""
    assert not {r.name for r in load_recipes()} & set(QC_CHAINS.values())


# --------------------------------------------------------------------------- #
# La brique ``truth_layout`` (départ de VV)
# --------------------------------------------------------------------------- #

_ALTO = b"""<?xml version="1.0" encoding="UTF-8"?>
<alto xmlns="http://www.loc.gov/standards/alto/ns-v4#"><Layout>
<Page ID="P1" WIDTH="1000" HEIGHT="1500"><PrintSpace>
<TextBlock ID="TB1" HPOS="90" VPOS="90" WIDTH="820" HEIGHT="60">
<TextLine ID="TL1" HPOS="100" VPOS="100" WIDTH="800" HEIGHT="40">
<String CONTENT="vrai" HPOS="100" VPOS="100" WIDTH="800" HEIGHT="40"/>
</TextLine></TextBlock></PrintSpace></Page></Layout></alto>"""


def test_truth_layout_reads_the_ground_truth_beside_the_image(tmp_path: Path) -> None:
    from cinoc.adapters.layout.truth_layout import TruthLayoutSource
    from cinoc.domain.artifacts import Artifact, ArtifactType
    from cinoc.domain.layout import CanonicalLayout
    from cinoc.pipeline.run_control import RunControl
    from cinoc.pipeline.types import RunContext

    (tmp_path / "p.gt.xml").write_bytes(_ALTO)
    (tmp_path / "p.xml").write_bytes(b"<alto/>")  # l'ALTO Gallica : jamais lu ici
    image = Artifact(
        id="i", document_id="p", type=ArtifactType.IMAGE,
        uri=str(tmp_path / "p.png"), content_hash="0" * 64,
    )  # fmt: skip
    module = TruthLayoutSource()
    out = module.execute(
        {ArtifactType.IMAGE: image}, {},
        RunContext(document_id="p", code_version="1", pipeline_name="x",
                   workspace_uri=str(tmp_path / "ws")),
        RunControl(),
    )  # fmt: skip
    layout = CanonicalLayout.model_validate_json(
        Path(str(out.artifacts[ArtifactType.LAYOUT].uri)).read_bytes()
    )
    (region,) = layout.pages[0].regions
    assert region.id == "TB1" and region.lines[0].id == "TL1"
    document = DocumentRef(id="p", image_uri=str(tmp_path / "p.png"))
    assert module.files_read(document) == (tmp_path / "p.gt.xml",)


def test_truth_layout_without_ground_truth_fails_the_step(tmp_path: Path) -> None:
    from cinoc.adapters.layout.truth_layout import TruthLayoutSource
    from cinoc.domain.artifacts import Artifact, ArtifactType
    from cinoc.domain.errors import AdapterStepError
    from cinoc.pipeline.run_control import RunControl
    from cinoc.pipeline.types import RunContext

    image = Artifact(
        id="i", document_id="p", type=ArtifactType.IMAGE,
        uri=str(tmp_path / "p.png"), content_hash="0" * 64,
    )  # fmt: skip
    with pytest.raises(AdapterStepError, match="p.gt.xml"):
        TruthLayoutSource().execute(
            {ArtifactType.IMAGE: image}, {},
            RunContext(document_id="p", code_version="1", pipeline_name="x"),
            RunControl(),
        )  # fmt: skip


# --------------------------------------------------------------------------- #
# La face CLI : ``cinoc run CONFIG --qc-segmentation``
# --------------------------------------------------------------------------- #


def _corpus_file(tmp_path: Path) -> Path:
    (tmp_path / "p.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
    (tmp_path / "p.gt.xml").write_bytes(_ALTO)
    chemin = tmp_path / "corpus.yaml"
    chemin.write_text(
        "corpus:\n  name: c\n  documents:\n  - id: p\n    image_uri: p.png\n"
        "    ground_truths:\n    - type: layout\n      uri: p.gt.xml\n",
        encoding="utf-8",
    )
    return chemin


def test_the_cli_plans_the_campaign_with_the_app_function(tmp_path: Path) -> None:
    from cinoc.app.loader import load_corpus_spec
    from cinoc.interfaces._cli_parser import build_parser
    from cinoc.interfaces._recipe_spec import spec_loader

    corpus = _corpus_file(tmp_path)
    args = build_parser().parse_args(
        ["run", str(corpus), "--qc-segmentation", "--set", "reco.lang=fra"]
    )
    spec = spec_loader(args)(corpus)
    expected = plan_qc_segmentation(
        load_corpus_spec(corpus),
        qc_segmentation_entries(settings=("reco.lang=fra",)),
        run_id=None,
    )
    assert spec.model_dump() == expected.model_dump()


@pytest.mark.parametrize("extra", [["--recipe", "ocr_simple"], ["--with", "alto"]])
def test_the_cli_campaign_refuses_extra_recipes(
    tmp_path: Path, extra: list[str]
) -> None:
    from cinoc.domain.errors import CinocError
    from cinoc.interfaces._cli_parser import build_parser
    from cinoc.interfaces._recipe_spec import spec_loader

    corpus = _corpus_file(tmp_path)
    args = build_parser().parse_args(["run", str(corpus), "--qc-segmentation", *extra])
    with pytest.raises(CinocError, match="qc-segmentation"):
        spec_loader(args)
