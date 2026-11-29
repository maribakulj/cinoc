"""``TesseractAdapter`` : conformité Module, validations, exécution (mockée)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from cinoc.adapters.ocr import _tesseract_cli as cli
from cinoc.adapters.ocr._tesseract_cli import tesseract_binary_version
from cinoc.adapters.ocr.tesseract import TesseractAdapter
from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.errors import AdapterStepError, RunCancelledError
from cinoc.pipeline.protocols import Module
from cinoc.pipeline.run_control import RunControl
from cinoc.pipeline.types import RunContext


def _image(path: Path) -> Artifact:
    return Artifact(
        id="doc1:init:image",
        document_id="doc1",
        type=ArtifactType.IMAGE,
        uri=str(path),
    )


def _ctx(workspace: Path | None) -> RunContext:
    return RunContext(
        document_id="doc1",
        code_version="t",
        pipeline_name="p",
        workspace_uri=None if workspace is None else str(workspace),
    )


#: TSV natif minimal : une ligne de structure (conf -1), un mot.
_TSV_MOT = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num"
    "\tleft\ttop\twidth\theight\tconf\ttext\n"
    "1\t1\t0\t0\t0\t0\t0\t0\t10\t10\t-1\t\n"
    "5\t1\t1\t1\t1\t1\t0\t0\t5\t5\t93\tmot\n"
)


def _mock_ocr(
    monkeypatch: pytest.MonkeyPatch,
    text: str,
    *,
    tsv: str | None = _TSV_MOT,
    alto: bytes | None = None,
) -> None:
    """Remplace l'appel du binaire : rend les sorties **produites**."""

    def fake(**kwargs: object) -> dict[str, bytes]:
        produced = {"txt": text.encode("utf-8")}
        if tsv is not None:
            produced["tsv"] = tsv.encode("utf-8")
        renderers = kwargs["renderers"]
        assert isinstance(renderers, tuple)
        if alto is not None and "alto" in renderers:
            produced["alto"] = alto
        return produced

    monkeypatch.setattr("cinoc.adapters.ocr.tesseract.run_tesseract", fake)


def test_satisfies_module_protocol() -> None:
    adapter = TesseractAdapter(label="fra", lang="fra")
    assert isinstance(adapter, Module)
    assert adapter.name == "tesseract:fra"
    assert adapter.version
    assert adapter.input_types == frozenset({ArtifactType.IMAGE})
    assert adapter.output_types == frozenset(
        {ArtifactType.RAW_TEXT, ArtifactType.CONFIDENCES}
    )


def test_rejects_injection_lang() -> None:
    with pytest.raises(AdapterStepError):
        TesseractAdapter(label="x", lang="fra; rm -rf /")


@pytest.mark.parametrize(
    "kwargs",
    [{"label": "bad label"}, {"label": "x", "psm": 99}, {"label": "x", "oem": 9}],
)
def test_rejects_invalid_config(kwargs: dict) -> None:
    with pytest.raises(AdapterStepError):
        TesseractAdapter(**kwargs)


def test_execute_writes_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_ocr(monkeypatch, "Texte reconnu")
    adapter = TesseractAdapter(label="fra", lang="fra")
    out = adapter.execute(
        {ArtifactType.IMAGE: _image(tmp_path / "doc1.png")},
        {},
        _ctx(tmp_path),
        RunControl(),
    )
    artifact = out.artifacts[ArtifactType.RAW_TEXT]
    assert artifact.type == ArtifactType.RAW_TEXT
    assert artifact.uri is not None
    assert Path(artifact.uri).read_text(encoding="utf-8") == "Texte reconnu"
    assert artifact.content_hash is not None


def test_requires_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_ocr(monkeypatch, "x")
    adapter = TesseractAdapter(label="fra")
    with pytest.raises(AdapterStepError):
        adapter.execute(
            {ArtifactType.IMAGE: _image(tmp_path / "doc1.png")},
            {},
            _ctx(None),
            RunControl(),
        )


def test_requires_image(tmp_path: Path) -> None:
    adapter = TesseractAdapter(label="fra")
    with pytest.raises(AdapterStepError):
        adapter.execute({}, {}, _ctx(tmp_path), RunControl())


def test_cancellation_raises(tmp_path: Path) -> None:
    adapter = TesseractAdapter(label="fra")
    control = RunControl()
    control.trigger_cancel()
    with pytest.raises(RunCancelledError):
        adapter.execute(
            {ArtifactType.IMAGE: _image(tmp_path / "doc1.png")},
            {},
            _ctx(tmp_path),
            control,
        )


@pytest.mark.live
def test_live_real_tesseract(tmp_path: Path) -> None:
    if shutil.which("tesseract") is None:
        pytest.skip("binaire tesseract absent")
    pil_image = pytest.importorskip("PIL.Image")
    from PIL import ImageDraw

    canvas = pil_image.new("RGB", (220, 64), "white")
    ImageDraw.Draw(canvas).text((10, 20), "Hello", fill="black")
    image_path = tmp_path / "doc1.png"
    canvas.save(image_path)
    adapter = TesseractAdapter(label="eng", lang="eng")
    out = adapter.execute(
        {ArtifactType.IMAGE: _image(image_path)}, {}, _ctx(tmp_path), RunControl()
    )
    assert out.artifacts[ArtifactType.RAW_TEXT].uri is not None


def test_execute_writes_confidences_sidecar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_ocr(monkeypatch, "mot")
    adapter = TesseractAdapter(label="fra", lang="fra")
    out = adapter.execute(
        {ArtifactType.IMAGE: _image(tmp_path)}, {}, _ctx(tmp_path), RunControl()
    )
    sidecar = out.artifacts[ArtifactType.CONFIDENCES]
    assert sidecar.uri is not None
    tokens = json.loads(Path(sidecar.uri).read_text(encoding="utf-8"))
    assert tokens == [{"text": "mot", "confidence": 0.93}]


def test_alto_disabled_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Sans ``alto`` : pas d'ALTO_XML déclaré ni produit (rétro-compatible).
    _mock_ocr(monkeypatch, "mot")
    adapter = TesseractAdapter(label="fra", lang="fra")
    assert ArtifactType.ALTO_XML not in adapter.output_types
    out = adapter.execute(
        {ArtifactType.IMAGE: _image(tmp_path)}, {}, _ctx(tmp_path), RunControl()
    )
    assert ArtifactType.ALTO_XML not in out.artifacts


def test_alto_emits_artifact(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # ``alto=True`` : un artefact ALTO_XML est déclaré et produit (octets fidèles).
    _mock_ocr(monkeypatch, "mot", alto=b"<alto>geom</alto>")
    adapter = TesseractAdapter(label="fra", lang="fra", alto=True)
    assert ArtifactType.ALTO_XML in adapter.output_types
    out = adapter.execute(
        {ArtifactType.IMAGE: _image(tmp_path)}, {}, _ctx(tmp_path), RunControl()
    )
    alto = out.artifacts[ArtifactType.ALTO_XML]
    assert alto.type == ArtifactType.ALTO_XML
    assert alto.uri is not None and alto.uri.endswith(".alto.xml")
    assert Path(alto.uri).read_bytes() == b"<alto>geom</alto>"
    assert alto.content_hash is not None


def test_alto_failure_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # ALTO = livrable demandé : une sortie absente lève (≠ confidences).
    _mock_ocr(monkeypatch, "mot", alto=None)
    adapter = TesseractAdapter(label="fra", lang="fra", alto=True)
    with pytest.raises(AdapterStepError):
        adapter.execute(
            {ArtifactType.IMAGE: _image(tmp_path)}, {}, _ctx(tmp_path), RunControl()
        )


@pytest.mark.parametrize("tsv", [None, "level\tconf\ttext\n5\tx\tmot\n"])
def test_confidences_failure_degrades_to_empty_sidecar(
    tsv: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Best-effort : un TSV absent ou illisible ne fait pas échouer l'OCR.
    _mock_ocr(monkeypatch, "mot", tsv=tsv)
    out = TesseractAdapter(label="fra", lang="fra").execute(
        {ArtifactType.IMAGE: _image(tmp_path)}, {}, _ctx(tmp_path), RunControl()
    )
    sidecar = out.artifacts[ArtifactType.CONFIDENCES]
    assert sidecar.uri is not None
    assert json.loads(Path(sidecar.uri).read_text(encoding="utf-8")) == []
    text = out.artifacts[ArtifactType.RAW_TEXT].uri
    assert text is not None and Path(text).read_text(encoding="utf-8") == "mot"


# --- Version du binaire → RunManifest (reproductibilité, §12) ------------------


def _completed(
    stdout: bytes = b"", stderr: bytes = b""
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.CompletedProcess(
        args=["tesseract", "--version"], returncode=0, stdout=stdout, stderr=stderr
    )


@pytest.fixture
def _resolved(monkeypatch: pytest.MonkeyPatch) -> None:
    """Un binaire « trouvé » : la sonde injectée répond à sa place."""
    monkeypatch.setattr(cli, "tesseract_binary", lambda: "tesseract")


@pytest.mark.usefixtures("_resolved")
def test_binary_version_reads_first_nonempty_line() -> None:
    # Bannière sur stdout : on garde la 1ʳᵉ ligne non vide (« tesseract 5.3.0 »).
    banner = b"tesseract 5.3.0\n leptonica-1.82.0\n"
    assert tesseract_binary_version(run=lambda *a, **k: _completed(stdout=banner)) == (
        "tesseract 5.3.0"
    )


@pytest.mark.usefixtures("_resolved")
def test_binary_version_reads_from_stderr() -> None:
    # Certains builds émettent la bannière sur stderr : on la lit quand même.
    banner = _completed(stderr=b"tesseract 5.4.1\n")
    assert tesseract_binary_version(run=lambda *a, **k: banner) == "tesseract 5.4.1"


@pytest.mark.usefixtures("_resolved")
def test_binary_version_none_when_absent() -> None:
    # Binaire absent ou timeout → None (best-effort, jamais une panne).
    def absent(*_a: object, **_k: object) -> subprocess.CompletedProcess[bytes]:
        raise FileNotFoundError("tesseract")

    assert tesseract_binary_version(run=absent) is None

    def slow(*_a: object, **_k: object) -> subprocess.CompletedProcess[bytes]:
        raise subprocess.TimeoutExpired(cmd="tesseract", timeout=10)

    assert tesseract_binary_version(run=slow) is None


def test_binary_version_none_when_not_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "tesseract_binary", lambda: None)
    assert tesseract_binary_version(run=lambda *a, **k: _completed(b"x")) is None


def test_system_binaries_hook_declares_the_name_only() -> None:
    # K4 : le hook déclare le **nom** du binaire ; Cinoc le résout (`shutil.which`),
    # lance lui-même `--version` et hache l'exécutable — la version n'est plus
    # lue ici (elle alimente `system_binaries_lock` depuis la définition calculée).
    assert TesseractAdapter(label="fra").system_binaries() == ("tesseract",)


def test_weight_paths_hook_names_the_traineddata_files(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from cinoc.adapters.ocr._tesseract_cli import Tessdata

    monkeypatch.setattr(
        cli,
        "installed_languages",
        lambda **_: Tessdata(directory=str(tmp_path), languages=("fra", "deu")),
    )
    paths = TesseractAdapter(label="fra", lang="fra+deu").weight_paths({})
    assert paths == (tmp_path / "deu.traineddata", tmp_path / "fra.traineddata")


def test_weight_paths_hook_empty_when_binary_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "installed_languages", lambda **_: None)
    assert TesseractAdapter(label="fra").weight_paths({}) == ()


# --------------------------------------------------------------------------- #
# Le psm selon la classe de région — la finesse que NDNP-Open-OCR applique
#
# Un pavé d'article et une publicité ne se lisent pas au même réglage : leur
# pipeline bascule de `--psm 6` (bloc uniforme) à `--psm 3` (analyse complète)
# selon la classe rendue par le segmenteur. Sans cette table, cinoc appliquait
# un réglage unique à toute la page.
# --------------------------------------------------------------------------- #


def test_the_psm_table_is_parsed() -> None:
    from cinoc.adapters.ocr.tesseract import parse_psm_by_class

    assert parse_psm_by_class("article:6, advertisement:3") == {
        "article": 6,
        "advertisement": 3,
    }
    assert parse_psm_by_class("") == {}


@pytest.mark.parametrize(
    "spec", ["article", "article:", "article:x", ":6", "article:99"]
)
def test_a_malformed_psm_table_raises(spec: str) -> None:
    """Elle **lève** au lieu d'être ignorée.

    Un réglage silencieusement perdu ne se voit pas : le run tourne, et l'écart
    n'apparaît que dans le CER, des heures plus tard.
    """
    from cinoc.adapters.ocr.tesseract import parse_psm_by_class

    with pytest.raises(AdapterStepError):
        parse_psm_by_class(spec)


def test_the_region_class_selects_the_psm() -> None:
    """C'est le contrat : la classe posée par le fan-out choisit le réglage."""
    from cinoc.adapters.ocr.tesseract import TesseractAdapter
    from cinoc.pipeline.fanout import REGION_TYPE_PARAM

    module = TesseractAdapter(
        label="x", psm=3, psm_by_class="article:6,author:6"
    )
    assert module._psm_for({REGION_TYPE_PARAM: "article"}) == 6
    assert module._psm_for({REGION_TYPE_PARAM: "photograph"}) == 3, (
        "une classe hors table retombe sur le psm déclaré, pas sur un défaut caché."
    )
    assert module._psm_for({}) == 3, "sans classe, le psm déclaré."


def test_without_a_table_nothing_changes() -> None:
    """Le comportement historique reste le défaut : aucun run existant ne bouge."""
    from cinoc.adapters.ocr.tesseract import TesseractAdapter
    from cinoc.pipeline.fanout import REGION_TYPE_PARAM

    module = TesseractAdapter(label="x", psm=6)
    assert module._psm_for({REGION_TYPE_PARAM: "advertisement"}) == 6


def test_le_dpi_arrive_sur_la_ligne_de_commande() -> None:
    """``--dpi`` n'apparaît que s'il est demandé, et le défaut ne change rien.

    **Pourquoi l'option existe.** Tesseract déduit la résolution des métadonnées
    du fichier. Une numérisation patrimoniale déclare volontiers 96 DPI alors
    qu'elle en fait 300 : tesseract en conclut une page d'un mètre de large et son
    analyse de mise en page rend « Empty page!! » — zéro bloc, sans erreur.
    Mesuré sur une page de la BnF, 5121 × 7198 px : zéro mot à la volée,
    6 987 mots avec ``--dpi 300``.
    """

    def options(dpi: int | None) -> list[str]:
        return cli.tesseract_command(
            "tesseract", "/p.png", "/o", lang="fra", psm=6, oem=3, dpi=dpi,
            renderers=("txt",),
        )[3:]

    assert options(None) == [
        "-l", "fra", "--oem", "3", "--psm", "6", "-c", "tessedit_create_txt=1",
    ]
    assert options(300) == [
        "-l", "fra", "--oem", "3", "--psm", "6", "--dpi", "300",
        "-c", "tessedit_create_txt=1",
    ]


def test_un_dpi_absurde_est_refuse() -> None:
    """Une valeur hors plage vient d'une faute de frappe, pas d'une intention."""
    from cinoc.adapters.ocr.tesseract import TesseractAdapter

    with pytest.raises(AdapterStepError, match="dpi"):
        TesseractAdapter(label="t", dpi=5)


def test_le_timeout_est_reglable_depuis_la_spec() -> None:
    """Une page de 37 Mpx dépasse les 120 s et se perdait **sans recours** :
    aucun réglage de spec ne permettait de la rattraper."""
    from cinoc.adapters.ocr.tesseract import DEFAULT_TIMEOUT, TesseractAdapter

    assert TesseractAdapter(label="x")._timeout == DEFAULT_TIMEOUT
    assert TesseractAdapter(label="x", timeout=900)._timeout == 900


def test_le_timeout_est_borne() -> None:
    """Zéro et négatif n'ont pas de sens ; au-delà du plafond, le délai ne
    protège plus de rien — la deadline du run borne déjà l'étape."""
    from cinoc.adapters.ocr.tesseract import TesseractAdapter

    for invalide in (0, -1, 3601):
        with pytest.raises(AdapterStepError, match="timeout"):
            TesseractAdapter(label="x", timeout=invalide)


def test_le_timeout_du_segmenteur_est_reglable_et_borne() -> None:
    from cinoc.adapters.layout.tesseract_layout import (
        DEFAULT_TIMEOUT,
        TesseractLayoutSegmenter,
    )

    assert TesseractLayoutSegmenter()._timeout == DEFAULT_TIMEOUT
    assert TesseractLayoutSegmenter(timeout=900)._timeout == 900
    with pytest.raises(AdapterStepError, match="timeout"):
        TesseractLayoutSegmenter(timeout=0)


def test_la_deadline_reste_l_autorite() -> None:
    """Le réglage est un **plafond par étape**, pas une permission : un run qui
    n'a plus que 5 s devant lui ne laisse pas 900 s à une étape."""
    from cinoc.domain.deadline import Deadline

    deadline = Deadline.in_seconds(5.0)
    assert deadline.clamp_to_remaining(900.0) <= 5.0
    # Infinie : le réglage de l'étape s'applique tel quel.
    assert Deadline(None).clamp_to_remaining(900.0) == 900.0


_ALTO_WITH_PATH = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n<alto>\n\t<Description>\n'
    b"\t\t<sourceImageInformation>\n"
    b"\t\t\t<fileName>/home/alice/corpus/a&b <c>.png</fileName>\n"
    b"\t\t</sourceImageInformation>\n\t</Description>\n<Layout/></alto>\n"
)


def test_l_alto_ne_publie_pas_le_chemin_absolu_de_l_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tesseract recopie dans ``fileName`` le chemin qu'il a lu — absolu, et
    **non échappé** (``&`` rend l'ALTO mal formé). Même règle que D5 (D-282) :
    aucun chemin local dans une sortie publiée ; le nom seul, échappé."""
    from cinoc.formats._xml import safe_parse_xml

    _mock_ocr(monkeypatch, "mot", alto=_ALTO_WITH_PATH)
    adapter = TesseractAdapter(label="fra", lang="fra", alto=True)
    image = tmp_path / "a&b <c>.png"
    out = adapter.execute(
        {ArtifactType.IMAGE: _image(image)}, {}, _ctx(tmp_path), RunControl()
    )
    alto = out.artifacts[ArtifactType.ALTO_XML]
    assert alto.uri is not None
    written = Path(alto.uri).read_bytes()
    assert b"/home/alice" not in written and str(tmp_path).encode() not in written
    assert b"<fileName>a&amp;b &lt;c&gt;.png</fileName>" in written
    root = safe_parse_xml(written)
    assert root.findtext(".//fileName") == "a&b <c>.png"
    # Le reste du fichier est intact, à l'octet.
    origine = b"/home/alice/corpus/a&b <c>.png"
    assert written.replace(b"a&amp;b &lt;c&gt;.png", origine) == _ALTO_WITH_PATH
    # La sortie ALTO change : la version d'adaptateur le dit (clé d'unité) ;
    # sans ALTO, texte et confidences sont ceux d'avant — version inchangée.
    assert adapter.version == "1.1"
    assert TesseractAdapter(label="fra", lang="fra").version == "1.0"


def test_un_alto_sans_filename_reste_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_ocr(monkeypatch, "mot", alto=b"<alto>geom</alto>")
    adapter = TesseractAdapter(label="fra", lang="fra", alto=True)
    out = adapter.execute(
        {ArtifactType.IMAGE: _image(tmp_path / "doc1.png")}, {}, _ctx(tmp_path),
        RunControl(),
    )
    uri = out.artifacts[ArtifactType.ALTO_XML].uri
    assert uri is not None and Path(uri).read_bytes() == b"<alto>geom</alto>"
