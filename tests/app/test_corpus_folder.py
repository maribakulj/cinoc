"""``corpus_from_folder`` : un dossier local qui est déjà le corpus, lu en place."""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.app.corpus_folder import (
    CorpusFolderError,
    corpus_from_folder,
    corpus_yaml_path,
)
from cinoc.domain.artifacts import ArtifactType

_PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16


def _page(
    dossier: Path, nom: str, *, gt: str | None = None, suffixe: str = ".png"
) -> None:
    (dossier / f"{nom}{suffixe}").write_bytes(_PNG)
    if gt is not None:
        (dossier / f"{nom}.gt.txt").write_text(gt, encoding="utf-8")


def test_each_image_is_paired_with_its_truth_by_the_upload_rule(tmp_path: Path) -> None:
    _page(tmp_path, "p1", gt="le soleil")
    _page(tmp_path, "p2")
    (tmp_path / "p2.txt").write_text("la lune", encoding="utf-8")
    (tmp_path / "p3.png").write_bytes(_PNG)
    lu = corpus_from_folder(tmp_path, name="c")
    assert lu.corpus.name == "c"
    par_id = {d.id: d for d in lu.corpus.documents}
    assert set(par_id) == {"p1", "p2", "p3"}
    assert [t.type for t in par_id["p1"].ground_truths] == [ArtifactType.RAW_TEXT]
    assert Path(par_id["p2"].ground_truths[0].uri).name == "p2.txt"
    assert lu.without_truth == ("p3",)  # nommée, pas écartée en silence


def test_nothing_is_written_nor_copied(tmp_path: Path) -> None:
    """Un ALTO ``<rad>.xml`` n'est pas une vérité, et le dossier reste intact :
    le ZIP en tirerait un ``.gt.txt`` dérivé, une lecture en place s'en garde."""
    _page(tmp_path, "p1")
    (tmp_path / "p1.xml").write_text("<alto/>", encoding="utf-8")
    avant = sorted(p.name for p in tmp_path.iterdir())
    lu = corpus_from_folder(tmp_path)
    assert lu.without_truth == ("p1",)
    assert sorted(p.name for p in tmp_path.iterdir()) == avant
    assert Path(str(lu.corpus.documents[0].image_uri)).parent == tmp_path.resolve()


def test_one_image_per_stem_in_suffix_order(tmp_path: Path) -> None:
    _page(tmp_path, "p1", gt="a")
    _page(tmp_path, "p1", suffixe=".jpg")
    (document,) = corpus_from_folder(tmp_path).corpus.documents
    assert str(document.image_uri).endswith("p1.png")


@pytest.mark.parametrize("colonne", ["cluster", "ark"])
def test_metadata_gives_cluster_and_strata(tmp_path: Path, colonne: str) -> None:
    _page(tmp_path, "l1", gt="a")
    _page(tmp_path, "l2", gt="b")
    meta = tmp_path / "meta.csv"
    meta.write_text(
        f"document,{colonne},stratum\nl1,page7,presse\nl2,page7,presse\n",
        encoding="utf-8",
    )
    corpus = corpus_from_folder(tmp_path, metadata=meta).corpus
    assert {d.cluster for d in corpus.documents} == {"page7"}
    assert corpus.documents[0].metadata["stratum"] == "presse"


@pytest.mark.parametrize(
    "contenu",
    [
        "document,cluster\nl1,a\nl1,b\n",  # document en double
        "document,cluster\ninconnu,a\n",  # document absent du dossier
        "cluster\na\n",  # colonne ``document`` manquante
    ],
)
def test_inconsistent_metadata_is_refused(tmp_path: Path, contenu: str) -> None:
    _page(tmp_path, "l1", gt="a")
    meta = tmp_path / "meta.csv"
    meta.write_text(contenu, encoding="utf-8")
    with pytest.raises(CorpusFolderError):
        corpus_from_folder(tmp_path, metadata=meta)


def test_a_folder_without_images_or_absent_is_refused(tmp_path: Path) -> None:
    with pytest.raises(CorpusFolderError, match="aucune image"):
        corpus_from_folder(tmp_path)
    with pytest.raises(CorpusFolderError, match="introuvable"):
        corpus_from_folder(tmp_path / "absent")


def test_the_yaml_goes_in_the_folder_or_a_parent(tmp_path: Path) -> None:
    """Relu confiné à son dossier, un YAML posé ailleurs ne retrouverait rien."""
    dossier = tmp_path / "pages"
    dossier.mkdir()
    assert corpus_yaml_path(dossier, None) == dossier.resolve() / "corpus.yaml"
    assert corpus_yaml_path(dossier, tmp_path / "c.yaml") == tmp_path / "c.yaml"
    with pytest.raises(CorpusFolderError, match="dossier parent"):
        corpus_yaml_path(dossier, tmp_path / "ailleurs" / "c.yaml")
